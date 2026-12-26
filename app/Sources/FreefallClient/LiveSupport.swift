import AVFoundation
import AppKit
import FreefallCore

extension AXNode: ContextNode {}

/// Answers `ax.query`: the actionable elements of the target app (or, only
/// in a session without a target, the frontmost app) with their frames in
/// screenshot pixels. The brain matches spoken targets ("the search field",
/// "the second result") against these before it pays for a grounding model.
public enum AXSearch {
    static let roles: Set<String> = AXNode.textRoles.union(AXNode.pressRoles).union([
        "AXStaticText", "AXCell", "AXRow", "AXImage", "AXLink", "AXDisclosureTriangle",
    ])

    /// The app AX may read. With a target set, only that target: the process
    /// instance the capture is bound to (pid plus start time) when there is
    /// one, else the target by name, bundle id or pid; nil when it is not
    /// running. Never another app then, not even the frontmost one. Only a
    /// session without a target falls back to the frontmost app.
    public static func app(target: String?, bound: ProcessIdentity? = nil) -> NSRunningApplication? {
        if let t = target {
            if let b = bound {
                guard ProcessIdentity.stillBound(b, current: ProcessIdentity.of(b.pid)) else { return nil }
                return NSRunningApplication(processIdentifier: b.pid)
            }
            return ScreenCapturer.targetProcess(t)
        }
        let own = ProcessInfo.processInfo.processIdentifier
        if let f = Apps.frontmost, f.processIdentifier != own { return f }
        // Freefall's own window is in front (the request was typed there): the
        // app under it is the one the user means. Without it the brain would
        // see no controls and could only click by guess.
        return Apps.topWindowPID(excluding: own).flatMap { NSRunningApplication(processIdentifier: $0) }
    }

    enum Hit: String { case element, plain, unknown }

    /// What a click at `p` in `pid` would hit: the control there, or the text,
    /// picture or cell when no control holds it. `unknown` when the app does
    /// not answer, for a password field and for a control with no name at all.
    /// `panel`: a floating panel is on top there. It may let clicks through to
    /// what is under it, so an empty spot on it proves nothing.
    static func hit(at p: CGPoint, pid: pid_t, panel: Bool = false, mapping: Mapping) -> (Hit, AXElementInfo?) {
        guard let node = AXNode.application(pid: pid).elementOrDeepest(at: p) else { return (.unknown, nil) }
        var chain = [node]
        while chain.count < 10, let up = chain.last?.parent, !["AXWindow", "AXSheet", "AXApplication", "AXWebArea"].contains(up.role) { chain.append(up) }
        let press = chain.first { AXNode.pressRoles.contains($0.role) || AXNode.textRoles.contains($0.role) }
        guard let target = press ?? chain.first(where: { roles.contains($0.role) }) else {
            let opens = chain.contains { ["AXDockItem", "AXMenuBarItem"].contains($0.role) }  // these only open something
            return (panel && !opens ? .unknown : .plain, nil)
        }
        let around = ElementContext.inheritedDialogText(target)
        guard var info = collect(roots: [target], mapping: mapping, limit: 1, maxNodes: 1,
                                 read: { $0.attributes($1) }, children: { $0.children }).first?.1 else {
            return (press == nil && !panel ? .plain : .unknown, nil)
        }
        if !around.isEmpty { info.dialog = around }
        return (.element, info)
    }

    /// Password fields (NSSecureTextField reports role AXTextField with
    /// subrole AXSecureTextField) are never listed, so their values never leave.
    public static func isSecure(role: String, subrole: String) -> Bool {
        ElementContext.isSecure(role: role, subrole: subrole)
    }

    /// The role the brain sees. A search field is a text field with subrole
    /// AXSearchField and is reported as AXSearchField: the safety gate lets
    /// Return there search without asking, and never trusts a field's label
    /// for that ("Email address" is a form field).
    public static func reportedRole(role: String, subrole: String) -> String {
        role == "AXTextField" && subrole == "AXSearchField" ? "AXSearchField" : role
    }

    public static func elements(of a: NSRunningApplication?, mapping: Mapping?, limit: Int = 300, maxNodes: Int = 4000) -> (String?, [AXElementInfo]) {
        let (name, found) = collect(of: a, mapping: mapping, limit: limit, maxNodes: maxNodes)
        return (name, found.map(\.1))
    }

    /// The walk behind `elements` and the element table (`ElementReader`):
    /// each listed element with its AX handle.
    static func collect(of a: NSRunningApplication?, mapping: Mapping?, limit: Int, maxNodes: Int,
                        scan: ((String) -> Void)? = nil, below: ((Int) -> Void)? = nil) -> (String?, [(AXNode, AXElementInfo)]) {
        guard let a, let m = mapping else { return (nil, []) }
        let root = AXNode.application(pid: a.processIdentifier)
        let windows = root.allWindows
        if windows.isEmpty { scan?(AXIsProcessTrusted() ? "no_windows" : "no_access") }
        let transient = transientRoots(root, windows: windows).map {
            (node: $0.node, layer: $0.layer, dialog: ElementContext.inheritedDialogText($0.node))
        }
        let found = collect(roots: windows, transient: transient, mapping: m, limit: limit, maxNodes: maxNodes,
                            read: { $0.attributes($1) }, children: { $0.children },
                            isSame: { CFEqual($0.element, $1.element) },
                            budgetHit: { scan?("node_budget") },
                            edge: windows.first?.frame.map { Double($0.maxY) }, below: { below?($0) })
        return (a.localizedName, found)
    }

    /// The same bounded walk for native AX handles and offline fixture nodes.
    static func collect<Node>(roots: [Node], transient: [(node: Node, layer: String, dialog: String)] = [],
                              mapping m: Mapping, limit: Int, maxNodes: Int,
                              read: (Node, [String]) -> AXAttributes, children: (Node) -> [Node],
                              isSame: (Node, Node) -> Bool = { _, _ in false },
                              budgetHit: () -> Void = {},
                              edge: Double? = nil, below: (Int) -> Void = { _ in }) -> [(Node, AXElementInfo)] {
        var out: [(Node, AXElementInfo)] = []
        // Items past the window's (or display's) bottom edge: the page goes on.
        let bottom = min(edge ?? .infinity, m.display.y + m.display.heightPt)
        var hidden = 0
        // Preserve open-container priority, inherited safety context and the
        // original walk caps. An open container is not walked twice.
        var stack: [(Node, String, String, String?, Bool, Bool)] = roots.map { ($0, "", "", nil, false, false) }
        stack += transient.reversed().map { ($0.node, "", $0.dialog, $0.layer, true, false) }
        var seen = 0
        // The caps come first, so the stack keeps what was never walked.
        while seen < maxNodes, out.count < limit, let (n, ancestor, dialog, inherited, isRoot, inTab) = stack.popLast() {
            seen += 1
            if !isRoot, transient.contains(where: { isSame($0.node, n) }) { continue }
            let identity = read(n, [kAXRoleAttribute, kAXSubroleAttribute])
            let role = identity.string(kAXRoleAttribute) ?? "", subrole = identity.string(kAXSubroleAttribute) ?? ""
            if isSecure(role: role, subrole: subrole) { continue }  // and nothing under it
            let layer = ElementContext.layer(role: role, subrole: subrole) ?? inherited
            let names = roles.contains(role) ? [kAXTitleAttribute, kAXDescriptionAttribute, kAXPositionAttribute, kAXSizeAttribute]
                                            : [kAXTitleAttribute, kAXDescriptionAttribute]
            let display = read(n, names)
            let title = display.string(kAXTitleAttribute) ?? "", label = display.string(kAXDescriptionAttribute) ?? ""
            if roles.contains(role), let f = display.frame, f.width > 1, f.height > 1, Double(f.minY) >= bottom - 1 { hidden += 1 }
            if roles.contains(role), let f = display.frame, f.width > 1, f.height > 1,
               let p0 = m.toShot(f.minX, f.minY), let p1 = m.toShot(min(f.maxX, m.display.x + m.display.widthPt - 0.5),
                                                                     min(f.maxY, m.display.y + m.display.heightPt - 0.5))
            {
                let detail = read(n, [kAXIdentifierAttribute, "AXPlaceholderValue", kAXHelpAttribute, kAXValueAttribute])
                let id = detail.string(kAXIdentifierAttribute) ?? ""
                let placeholder = detail.string("AXPlaceholderValue") ?? ""
                let help = String((detail.string(kAXHelpAttribute) ?? "").prefix(ElementContext.nameLimit))
                let value = String((detail.string(kAXValueAttribute) ?? "").prefix(120))
                let named = !(title.isEmpty && label.isEmpty && id.isEmpty && placeholder.isEmpty && value.isEmpty)
                let closes = ElementContext.closes(role: role, subrole: subrole, name: title.isEmpty ? label : title, inTab: inTab)
                if named || closes != nil || ElementContext.listsUnnamed(pressable: AXNode.pressRoles.contains(role), help: help, ancestor: ancestor) {
                    let unnamed = title.isEmpty && label.isEmpty && placeholder.isEmpty && help.isEmpty && id.isEmpty
                    out.append((n, AXElementInfo(role: reportedRole(role: role, subrole: subrole), title: title.nilIfEmpty, label: label.nilIfEmpty, placeholder: placeholder.nilIfEmpty,
                                                 id: id.nilIfEmpty, value: value.nilIfEmpty,
                                                 x: p0.x, y: p0.y, w: max(1, p1.x - p0.x), h: max(1, p1.y - p0.y),
                                                 help: help.nilIfEmpty, ancestor: unnamed ? ancestor.nilIfEmpty : nil,
                                                 dialog: dialog.nilIfEmpty, layer: layer, closes: closes)))
                }
            }
            // Text fields and buttons rarely hold more actionable children.
            if !AXNode.textRoles.contains(role) {
                let own = title.isEmpty ? label : title
                let childAncestor = ElementContext.ancestor(role: role, ownName: own, inherited: ancestor)
                let childDialog = ElementContext.isDialog(role: role, subrole: subrole, title: own)
                    ? dialogText(roots: children(n), title: own, read: read, children: children) : dialog
                let tab = inTab || ElementContext.isTab(role: role, subrole: subrole)
                stack.append(contentsOf: children(n).reversed().map { ($0, childAncestor, childDialog, layer, false, tab) })
            }
        }
        // Out of nodes with more left to walk (not out of room in the table,
        // which the caller reports as truncated): a missing control may be unread.
        if seen >= maxNodes, out.count < limit, !stack.isEmpty { budgetHit() }
        if hidden > 0 { below(hidden) }
        return out
    }

    /// The app's open menus, popovers, sheets and dialogs, found cheaply
    /// (a few attribute reads, no tree walk): dialog windows, sheets and
    /// popovers directly in a window, menus and popovers hanging off the
    /// app (context and pop-up menus), the open menu of the menu bar, and
    /// the container the focused element sits in. Closed menus have no
    /// frame and are left out. Never another app: everything comes from `root`.
    static func transientRoots(_ root: AXNode, windows: [AXNode]) -> [(node: AXNode, layer: String)] {
        var out: [(node: AXNode, layer: String)] = []
        func add(_ n: AXNode) {
            guard let layer = ElementContext.layer(role: n.role, subrole: n.subrole) else { return }
            guard let f = n.frame, f.width > 1, f.height > 1 else { return }
            if out.contains(where: { CFEqual($0.node.element, n.element) }) { return }
            out.append((n, layer))
        }
        root.children.forEach(add)  // context and pop-up menus
        for w in windows {
            add(w)  // a dialog or alert window
            w.children.forEach(add)  // its sheet or popover
        }
        // An open menu bar menu hangs off its selected item.
        if let bar = root.node(kAXMenuBarAttribute) {
            for item in bar.children where (item.attr(kAXSelectedAttribute) as? Bool) == true { item.children.forEach(add) }
        }
        // Focus sits in what just opened (a menu item, a popover's field).
        var p = root.focused
        for _ in 0..<16 {
            guard let n = p else { break }
            let role = n.role
            if ElementContext.layer(role: role, subrole: n.subrole) != nil {
                add(n)
                break
            }
            if role == "AXApplication" || role == "AXWindow" { break }
            p = n.parent
        }
        return out
    }

    /// A dialog's title and the text in it (static texts, a bounded walk,
    /// never under a password field), for the gate: "Delete “Report 12”?
    /// This cannot be undone."
    static func dialogText(_ d: AXNode, title: String, maxNodes: Int = 80) -> String {
        dialogText(roots: d.children, title: title, maxNodes: maxNodes, read: { $0.attributes($1) }, children: { $0.children })
    }

    static func dialogText<Node>(roots: [Node], title: String, maxNodes: Int = 80,
                                 read: (Node, [String]) -> AXAttributes, children: (Node) -> [Node]) -> String {
        var texts: [String] = []
        var stack = Array(roots.reversed())
        var seen = 0
        while let n = stack.popLast(), seen < maxNodes {
            seen += 1
            let identity = read(n, [kAXRoleAttribute, kAXSubroleAttribute])
            let role = identity.string(kAXRoleAttribute) ?? ""
            if isSecure(role: role, subrole: identity.string(kAXSubroleAttribute) ?? "") { continue }
            if role == "AXStaticText", let v = read(n, [kAXValueAttribute]).string(kAXValueAttribute), !v.isEmpty { texts.append(v) }
            stack.append(contentsOf: children(n).reversed())
        }
        return ElementContext.dialogText(title: title, texts: texts)
    }

    /// The focused element of the app AX may read (`app(target:bound:)`):
    /// its role, name (title, description, placeholder, help, else its
    /// nearest named ancestor) and the dialog around it. Never a value.
    /// Call it off the main thread: an app that hangs answers late.
    public static func focus(of a: NSRunningApplication?) -> (role: String, title: String, context: String)? {
        guard let a else { return nil }
        let root = AXNode.application(pid: a.processIdentifier)
        AXUIElementSetMessagingTimeout(root.element, 0.1)
        guard let f = root.focused else { return nil }
        let role = isSecure(role: f.role, subrole: f.subrole) ? "AXSecureTextField" : reportedRole(role: f.role, subrole: f.subrole)
        var title = ElementContext.name(title: f.title, label: f.label, placeholder: f.string("AXPlaceholderValue") ?? "",
                                        help: f.string(kAXHelpAttribute) ?? "")
        var context = ""
        var p = f.parent
        var depth = 0
        while let n = p, depth < 12, n.role != "AXApplication" {
            depth += 1
            let own = n.title.isEmpty ? n.label : n.title
            if title.isEmpty, n.role != "AXWindow", !own.isEmpty { title = String(own.prefix(ElementContext.nameLimit)) }
            if context.isEmpty, ElementContext.isDialog(role: n.role, subrole: n.subrole, title: own) {
                context = dialogText(n, title: own)
            }
            if !title.isEmpty && !context.isEmpty { break }
            p = n.parent
        }
        return (role, title, context)
    }

    /// The app's on-screen window rectangles in frame pixels (the same
    /// rectangles the capture mask keeps), so the brain can check that a
    /// frame shows nothing outside them.
    public static func windowRects(of a: NSRunningApplication?, mapping: Mapping?) -> [[Int]] {
        guard let a, let m = mapping else { return [] }
        return CaptureSource.maskRects(windows: ScreenCapturer.windowBounds(pid: a.processIdentifier), mapping: m)
    }
}

extension String {
    var nilIfEmpty: String? { isEmpty ? nil : self }
}

/// Plays the live agent's voice (PCM16 24 kHz mono chunks) as it streams in.
public final class VoicePlayer {
    let engine = AVAudioEngine()
    let node = AVAudioPlayerNode()
    let format = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 24_000, channels: 1, interleaved: false)!
    var started = false
    public var onLevel: ((Double) -> Void)?

    public init() {}

    public func play(_ pcm: Data) {
        let n = pcm.count / 2
        guard n > 0, let buf = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(n)) else { return }
        buf.frameLength = AVAudioFrameCount(n)
        var samples = [Int16](repeating: 0, count: n)
        _ = samples.withUnsafeMutableBytes { pcm.copyBytes(to: $0) }
        let dst = buf.floatChannelData![0]
        for i in 0..<n { dst[i] = Float(Int16(littleEndian: samples[i])) / 32768 }
        onLevel?(AudioLevel.level(samples))
        if !started {
            engine.attach(node)
            engine.connect(node, to: engine.mainMixerNode, format: format)
            do { try engine.start() } catch { return }
            node.play()
            started = true
        }
        node.scheduleBuffer(buf)
    }

    /// Barge-in: drop whatever is still queued.
    public func flush() {
        guard started else { return }
        node.stop()
        node.play()
    }

    public func stop() {
        guard started else { return }
        node.stop()
        engine.stop()
        started = false
    }
}
