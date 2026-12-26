import CryptoKit
import Foundation

/// What a yes covers: the control an action lands on, and everything readable
/// in the dialog or window around it (recipient, subject, body, attachment
/// names, amounts), as one digest. The few lines the review card shows
/// (ReviewDetails) stay in memory only while the question or its yes is open.
/// Neither they nor the digest ever leave this Mac.
///
/// Limits, on purpose stated here: this sees only what the app exposes
/// through Accessibility, and reading it and acting on it are two steps. The
/// executor does them back to back, but macOS has no way to make them one, so
/// a change in the instant between them cannot be ruled out.
public enum ApprovalScope {
    public struct Snapshot: Equatable, Sendable {
        public var digest: String
        /// The target's place in the reading order: two buttons with the same
        /// name are not the same target.
        public var place: Int
    }

    /// Why the surroundings cannot be tied to a yes. Each one means no.
    public enum Unreadable: String, Error, Sendable {
        case noWindow  // no dialog or window around the target
        case targetMissing  // the target is not in its own window's tree
        case password  // a password field: its content is never read, so never checked
        case tooLarge, tooSlow
        case nothingToCheck  // the app shows Accessibility no text at all here
    }

    /// What is read of one element, so a client can fetch it all in one call.
    public struct Facts<N> {
        public var role, subrole, title, label: String
        public var value: String?
        public var children: [N]
        public init(role: String, subrole: String, title: String, label: String, value: String?, children: [N]) {
            self.role = role
            self.subrole = subrole
            self.title = title
            self.label = label
            self.value = value
            self.children = children
        }
    }

    public static func facts<N: ContextNode>(_ n: N) -> Facts<N> {
        let role = n.role, subrole = n.subrole
        // A password field's value is never read.
        let secure = ElementContext.isSecure(role: role, subrole: subrole)
        return Facts(role: role, subrole: subrole, title: n.title, label: n.label, value: secure ? nil : n.value,
                     children: n.children)
    }

    public static let maxNodes = 4000
    static let maxDepth = 64
    /// They move by themselves and say nothing about the action.
    static let ignoredRoles: Set<String> = [
        "AXScrollBar", "AXValueIndicator", "AXBusyIndicator", "AXProgressIndicator", "AXMenuBar",
    ]

    /// A group with no text and nothing in it. Chrome drops one and adds it
    /// back when its window gets the keyboard again, which is what happens as
    /// the review card closes.
    static func saysNothing<N>(_ f: Facts<N>) -> Bool {
        f.role == "AXGroup" && f.children.isEmpty && f.title.isEmpty && f.label.isEmpty && (f.value ?? "").isEmpty
    }

    /// A tab that is not the one on show: its name ("(3) Inbox") can change at
    /// any time and says nothing about this page. Which tab is on show counts.
    static func isOtherTab<N>(_ f: Facts<N>) -> Bool {
        f.role == "AXRadioButton" && f.subrole == "AXTabButton" && ["0", "false"].contains(f.value ?? "")
    }

    static let editableRoles: Set<String> = ["AXTextField", "AXTextArea", "AXSearchField", "AXComboBox"]

    /// The nearest dialog or window that holds `target`, and the window's
    /// title when a dialog inside it was found first.
    static func scope<N: ContextNode>(of target: N) -> (root: N, window: String)? {
        var node: N? = target
        var root: N?
        for _ in 0..<maxDepth {
            guard let n = node else { break }
            let role = n.role
            if role == "AXWindow" { return (root ?? n, n.title) }
            if role == "AXApplication" { break }
            if root == nil, ElementContext.isDialog(role: role, subrole: n.subrole) { root = n }
            node = n.parent
        }
        return root.map { ($0, "") }
    }

    /// Read `target` and its surroundings now. `expired` is asked at every
    /// node, so a stop or a slow app ends the read.
    /// - Returns: the snapshot, and the text fields in it with what they held,
    ///   for a last quick look (`unchanged`).
    public static func read<N: ContextNode>(target: N, same: (N, N) -> Bool, expired: () -> Bool = { false },
                                            facts: (N) -> Facts<N> = { ApprovalScope.facts($0) }) throws
        -> (snapshot: Snapshot, fields: [(node: N, value: String)], details: ReviewDetails)
    {
        guard let (root, window) = scope(of: target) else { throw Unreadable.noWindow }
        var hash = SHA256()
        func add(_ s: String) {
            // Length first: "ab" + "c" is not "a" + "bc".
            hash.update(data: Data("\(s.utf8.count):".utf8))
            hash.update(data: Data(s.utf8))
        }
        add(window)
        var stack: [(node: N, depth: Int)] = [(root, 0)]
        var read = 0, seen = 0, texts = 0
        var place: Int?
        var fields: [(node: N, value: String)] = []
        var details = ReviewDetails()
        while let (n, depth) = stack.popLast() {
            if expired() { throw Unreadable.tooSlow }
            read += 1
            guard read <= maxNodes else { throw Unreadable.tooLarge }
            let f = facts(n)
            if ignoredRoles.contains(f.role) { continue }
            let isTarget = same(n, target)
            if !isTarget, saysNothing(f) { continue }
            seen += 1
            guard !ElementContext.isSecure(role: f.role, subrole: f.subrole) else { throw Unreadable.password }
            if isTarget {
                place = seen
                details.target = f.title.isEmpty ? f.label : f.title
            }
            let value = f.value ?? ""
            let own = !isTarget && isOtherTab(f) ? ["", "", value] : [f.title, f.label, value]
            add(String(depth)); add(f.role); add(f.subrole)
            own.forEach(add)
            if !isTarget, own.contains(where: { !$0.isEmpty }) { texts += 1 }
            own.forEach { details.scan($0) }
            if editableRoles.contains(f.role) {
                fields.append((n, value))
                details.add(role: f.role, name: f.title.isEmpty ? f.label : f.title, value: value)
            }
            for c in f.children.reversed() { stack.append((c, depth + 1)) }
        }
        guard let place else { throw Unreadable.targetMissing }
        guard texts > 0 || !window.isEmpty else { throw Unreadable.nothingToCheck }
        let digest = hash.finalize().map { String(format: "%02x", $0) }.joined()
        return (Snapshot(digest: digest, place: place), fields, details)
    }

    /// Would a click that hits `hit` press `target`? Only when it is the target
    /// or something inside it (the text of a button), never what covers it.
    public static func pressing<N: ContextNode>(_ hit: N?, presses target: N, same: (N, N) -> Bool) -> Bool {
        var at = hit
        for _ in 0..<12 {
            guard let n = at else { return false }
            if same(n, target) { return true }
            at = n.parent
        }
        return false
    }

    /// The text fields read first may have changed while the rest was read:
    /// look at just those once more.
    public static func unchanged<N: ContextNode>(_ fields: [(node: N, value: String)]) -> Bool {
        fields.allSatisfy { ($0.node.value ?? "") == $0.value }
    }
}

/// What became of one command, as far as this Mac can tell.
public enum CommandEffect: String, Codable, Sendable {
    /// The app or the system confirmed the action.
    case finished
    /// Nothing of it was posted.
    case cancelled
    /// Something was posted, and nothing confirms what it did.
    case unknown
}
