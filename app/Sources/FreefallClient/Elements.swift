import AppKit
import FreefallCore

/// Reads the target app's element table (`ax.elements`) with the same walk
/// `ax.query` uses (`AXSearch`), and re-reads one element before acting.
///
/// Privacy: only the app the capture is bound to (pid plus start time) is
/// read, never another app; password fields and what is under them are never
/// listed; elements whose top-left is not on the frame are skipped.
public enum ElementReader {
    /// Electron and Chromium apps (Mattermost, Slack, VS Code) build
    /// their accessibility tree only when asked: set AXManualAccessibility once
    /// per process. Other apps ignore the attribute.
    /// What is known about one process's enable attempts: only a success
    /// stops the asking; a failure (no permission yet, app still starting)
    /// is retried, a bounded number of times. A new process that reuses the
    /// pid has a different launch date and starts over.
    struct AskState: Equatable {
        var launch: Date?
        var enabled = false
        var tries = 0
    }
    static let maxEnableTries = 3
    private static var electronAsked: [pid_t: AskState] = [:]
    private static let electronLock = NSLock()

    /// Whether to ask this process now, and the state to keep. Pure, so the
    /// retry and reuse rules are testable.
    static func nextAsk(_ prior: AskState?, launch: Date?) -> (ask: Bool, state: AskState) {
        var st = prior ?? AskState(launch: launch)
        if st.launch != launch { st = AskState(launch: launch) }
        guard !st.enabled, st.tries < maxEnableTries else { return (false, st) }
        st.tries += 1
        return (true, st)
    }

    /// Chrome answers AXManualAccessibility with "unsupported". It builds the
    /// tree of its pages (about 250 ms, Chrome 159) once an assistive app asks
    /// for the role of the application itself; reading its windows is not
    /// enough. Only a read, so nothing in the browser is changed, and done for
    /// every table because Chrome may drop the tree again.
    static func wakePageTree(_ app: AXUIElement) {
        var role: CFTypeRef?
        AXUIElementCopyAttributeValue(app, kAXRoleAttribute as CFString, &role)
    }

    static func enableElectronAccessibility(_ app: NSRunningApplication) {
        let pid = app.processIdentifier
        electronLock.lock()
        let (ask, state) = nextAsk(electronAsked[pid], launch: app.launchDate)
        electronAsked[pid] = state
        electronLock.unlock()
        guard ask else { return }
        let err = AXUIElementSetAttributeValue(AXUIElementCreateApplication(pid), "AXManualAccessibility" as CFString, kCFBooleanTrue)
        electronLock.lock()
        if err == .success, var done = electronAsked[pid] {
            done.enabled = true
            electronAsked[pid] = done
        }
        electronLock.unlock()
    }

    /// Roles the model acts on directly (listed first).
    static let actionable: Set<String> = AXNode.textRoles.union(AXNode.pressRoles).union(["AXCell", "AXRow"])

    public static func snapshot(_ n: AXNode) -> ElementSnapshot? {
        snapshot(pid: n.pid, read: n.attributes)
    }

    /// Both table construction and execution call this afresh. Geometry,
    /// identity and enabled state travel together; no value or child is read.
    static func snapshot(pid: pid_t, read: ([String]) -> AXAttributes) -> ElementSnapshot? {
        let a = read([kAXRoleAttribute, kAXPositionAttribute, kAXSizeAttribute, kAXTitleAttribute,
                      kAXDescriptionAttribute, "AXPlaceholderValue", kAXIdentifierAttribute, kAXEnabledAttribute])
        let role = a.string(kAXRoleAttribute) ?? ""
        guard !role.isEmpty, let f = a.frame else { return nil }  // gone, or not on screen
        let name = [kAXTitleAttribute, kAXDescriptionAttribute, "AXPlaceholderValue", kAXIdentifierAttribute]
            .map { a.string($0) ?? "" }.joined(separator: "\u{1F}")
        return ElementSnapshot(role: role, name: name, frame: [Double(f.minX), Double(f.minY), Double(f.width), Double(f.height)],
                               enabled: a.enabled, pid: pid)
    }

    /// The numbered table for one frame: actionable and enabled first, at most `limit`.
    public static func table(of app: NSRunningApplication?, mapping: Mapping?, limit: Int = ElementOrdering.defaultLimit)
        -> (entries: [ElementEntry<AXNode>], truncated: Bool)
    {
        let r = read(of: app, mapping: mapping, limit: limit)
        return (r.entries, r.truncated)
    }

    /// `table` plus why the read was incomplete (AXElements.scan), if it was.
    public static func read(of app: NSRunningApplication?, mapping: Mapping?, limit: Int = ElementOrdering.defaultLimit)
        -> (entries: [ElementEntry<AXNode>], truncated: Bool, scan: String?, below: Int?)
    {
        if let app {
            if app.processIdentifier != getpid() { wakePageTree(AXUIElementCreateApplication(app.processIdentifier)) }
            enableElectronAccessibility(app)
        }
        var scan: String?, below: Int?
        let (_, found) = AXSearch.collect(of: app, mapping: mapping, limit: limit * 3, maxNodes: maxNodes, scan: { scan = $0 }, below: { below = $0 })
        let entries: [ElementEntry<AXNode>] = found.compactMap { node, info in
            guard let snap = snapshot(node) else { return nil }
            return ElementEntry(info: info, actionable: actionable.contains(info.role), snapshot: snap, ref: node)
        }
        let (numbered, cut) = ElementOrdering.numbered(entries, limit: limit)
        return (numbered, cut || found.count >= limit * 3, scan, below)
    }

    static let maxNodes = 4000
}
