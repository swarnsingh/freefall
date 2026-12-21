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
    private static var electronAsked = Set<pid_t>()
    private static let electronLock = NSLock()
    static func enableElectronAccessibility(_ pid: pid_t) {
        electronLock.lock()
        let first = electronAsked.insert(pid).inserted
        electronLock.unlock()
        guard first else { return }
        AXUIElementSetAttributeValue(AXUIElementCreateApplication(pid), "AXManualAccessibility" as CFString, kCFBooleanTrue)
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
        -> (entries: [ElementEntry<AXNode>], truncated: Bool, scan: String?)
    {
        if let app { enableElectronAccessibility(app.processIdentifier) }
        var scan: String?
        let (_, found) = AXSearch.collect(of: app, mapping: mapping, limit: limit * 3, maxNodes: maxNodes) { scan = $0 }
        let entries: [ElementEntry<AXNode>] = found.compactMap { node, info in
            guard let snap = snapshot(node) else { return nil }
            return ElementEntry(info: info, actionable: actionable.contains(info.role), snapshot: snap, ref: node)
        }
        let (numbered, cut) = ElementOrdering.numbered(entries, limit: limit)
        return (numbered, cut || found.count >= limit * 3, scan)
    }

    static let maxNodes = 4000
}
