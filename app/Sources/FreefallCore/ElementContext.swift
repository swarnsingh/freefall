import Foundation

/// What the brain's safety gate reads around an element besides its own
/// name: the dialog it sits in and, for an element with no name, its nearest
/// named ancestor. Pure rules, so they are testable without the
/// Accessibility API.
public enum ElementContext {
    public static let dialogLimit = 200
    public static let nameLimit = 120

    /// A container whose title and text make the context of the buttons in
    /// it: a sheet, a dialog or alert window, or a web page's dialog (a group
    /// with subrole AXApplicationDialog or AXApplicationAlertDialog, from
    /// role="dialog" and role="alertdialog"). An OK button under "Delete
    /// “Report 12”? This cannot be undone." is a delete. Titled groups are
    /// not: a settings pane titled "Notifications for sent mail" would make
    /// every switch in it ask.
    public static func isDialog(role: String, subrole: String, title _: String = "") -> Bool {
        role == "AXSheet" || role == "AXDialog" || subrole == "AXDialog" || subrole == "AXSystemDialog"
            || subrole == "AXApplicationDialog" || subrole == "AXApplicationAlertDialog"
    }

    /// Containers that open on top of an app for a moment: an open menu, a
    /// popover, a sheet, a dialog or alert window. What sits in one is what
    /// the user is looking at, and controls behind it are often covered, so
    /// the element table lists it first (`layer`).
    public static func layer(role: String, subrole: String) -> String? {
        switch role {
        case "AXMenu": return "menu"
        case "AXPopover": return "popover"
        case "AXSheet": return "sheet"
        case "AXDialog": return "dialog"
        default:
            return subrole == "AXDialog" || subrole == "AXSystemDialog" || subrole == "AXApplicationDialog"
                || subrole == "AXApplicationAlertDialog" ? "dialog" : nil
        }
    }

    /// The dialog's title, then its texts, on one line and capped.
    public static func dialogText(title: String, texts: [String], limit: Int = dialogLimit) -> String {
        let parts = ([title] + texts).map { $0.split(whereSeparator: \.isWhitespace).joined(separator: " ") }
            .filter { !$0.isEmpty }
        var seen = Set<String>()
        let unique = parts.filter { seen.insert($0).inserted }
        return String(unique.joined(separator: " ").prefix(limit))
    }

    /// The name an element is reported by: title, description, placeholder,
    /// then help (tooltip). Empty when it has none of them.
    public static func name(title: String, label: String, placeholder: String, help: String) -> String {
        let n = [title, label, placeholder, help].first { !$0.trimmingCharacters(in: .whitespaces).isEmpty } ?? ""
        return String(n.prefix(nameLimit))
    }

    /// The name an unnamed element inherits for its children: its own title
    /// or description, else the one it inherited. Windows pass theirs on
    /// to nobody: a document title ("Blog post draft") says nothing about
    /// the buttons in it.
    public static func ancestor(role: String, ownName: String, inherited: String) -> String {
        if role == "AXWindow" { return "" }
        return ownName.isEmpty ? inherited : String(ownName.prefix(nameLimit))
    }

    /// An unnamed control is listed when it has a tooltip or a named
    /// ancestor, so a pixel click on it can still be named for the gate.
    public static func listsUnnamed(pressable: Bool, help: String, ancestor: String) -> Bool {
        pressable && !(help.isEmpty && ancestor.isEmpty)
    }

    public static func isTab(role: String, subrole: String) -> Bool { subrole == "AXTabButton" }

    /// What pressing a button closes: "window" for a window's own close
    /// button, "tab" for a button in a tab of the tab strip. Chrome calls
    /// that one just "Close", as many harmless buttons are called, and the
    /// name changes with the language, so its place decides. The other
    /// button found there is the one for sound.
    public static func closes(role: String, subrole: String, name: String, inTab: Bool) -> String? {
        if subrole == "AXCloseButton" { return "window" }
        guard inTab, role == "AXButton" else { return nil }
        let n = name.lowercased()
        return ["mute", "audio", "sound"].contains(where: n.contains) ? nil : "tab"
    }

    /// A password field: never read, and nothing under it either.
    public static func isSecure(role: String, subrole: String) -> Bool {
        role == "AXSecureTextField" || subrole == "AXSecureTextField"
    }

    /// A dialog's title and the text in it (static texts, a bounded walk,
    /// never under a password field), for the gate: "Delete “Report 12”?
    /// This cannot be undone."
    public static func dialogText<N: ContextNode>(of d: N, title: String, maxNodes: Int = 80) -> String {
        dialogText(of: d, title: title, maxNodes: maxNodes, mayRead: { _ in true }) ?? ""
    }

    private static func dialogText<N: ContextNode>(of d: N, title: String, maxNodes: Int = 80,
                                                   mayRead: (N) -> Bool) -> String? {
        var texts: [String] = []
        var stack = Array(d.children.reversed())
        var seen = 0
        while let n = stack.popLast(), seen < maxNodes {
            seen += 1
            guard mayRead(n) else { return nil }
            let role = n.role
            if isSecure(role: role, subrole: n.subrole) { continue }
            if role == "AXStaticText", let v = n.value, !v.isEmpty { texts.append(v) }
            stack.append(contentsOf: n.children.reversed())
        }
        return dialogText(title: title, texts: texts)
    }

    /// Whether a dialog read at click time is the one the element was listed
    /// in. Panels keep loading labels ("Where:", "Tags:") after they appear,
    /// so when both readings ask a question, the questions decide: the same
    /// question is the same dialog, a different one is not. Without a
    /// question the texts must match exactly.
    public static func sameDialog(_ listed: String, _ now: String) -> Bool {
        if listed == now { return true }
        let a = questions(listed), b = questions(now)
        // A title or label glued on the front ("save Do you want ...?") is
        // not a different question: one must end with the other.
        return !a.isEmpty && a.count == b.count && zip(a, b).allSatisfy { x, y in
            min(x.count, y.count) >= 12 && (x.hasSuffix(y) || y.hasSuffix(x))
        }
    }

    /// The sentences of a dialog that say what it does ("Report A will be
    /// deleted.", "Are you sure?"). A label ending in ":" ("Where:") is not
    /// one. Dropping the statements let "Report A will be deleted. Are you
    /// sure?" match "Report B ..." too.
    static func questions(_ text: String) -> [String] {
        var out: [String] = []
        var current = ""
        for ch in text {
            if ch == ":" { current = ""; continue }
            current.append(ch)
            if ch == "?" || ch == "." || ch == "!" {
                let s = current.trimmingCharacters(in: .whitespaces)
                if !s.isEmpty { out.append(s) }
                current = ""
            }
        }
        return out
    }

    /// Recheck a listed dialog from the target's parent. nil means the
    /// dialog could not be verified. An empty dialog returns "".
    /// `mayReadText` reads the dialog's own text: Save and Open panels run in
    /// a system process, so their text has another pid than the app's
    /// ancestors (`mayRead`). nil: `mayRead` for both.
    public static func currentDialogText<N: ContextNode>(from parent: N?, maxDepth: Int = 32, mayRead: (N) -> Bool,
                                                         mayReadText: ((N) -> Bool)? = nil) -> String? {
        var p = parent
        for _ in 0..<max(0, maxDepth) {
            guard let a = p, mayRead(a) else { return nil }
            let role = a.role, subrole = a.subrole
            guard !isSecure(role: role, subrole: subrole) else { return nil }
            if isDialog(role: role, subrole: subrole) {
                let title = a.title
                let shown = title.isEmpty ? a.label : title
                if let readText = mayReadText { return dialogText(of: a, title: shown, mayRead: readText) }
                return dialogText(of: a, title: shown, mayRead: mayRead)
            }
            if role == "AXWindow" || role == "AXApplication" { break }
            p = a.parent
        }
        return nil
    }

    /// The dialog text an open container inherits when the walk starts at
    /// the container itself rather than at its window: that of its nearest
    /// dialog ancestor, up to and including its window. A popover in a
    /// "Delete account? This cannot be undone." dialog keeps that text for
    /// the gate. "" when no ancestor up to the window is a dialog.
    public static func inheritedDialogText<N: ContextNode>(_ n: N, maxDepth: Int = 32) -> String {
        var p = n.parent
        var depth = 0
        while let a = p, depth < maxDepth {
            depth += 1
            let own = a.title.isEmpty ? a.label : a.title
            if isDialog(role: a.role, subrole: a.subrole, title: own) { return dialogText(of: a, title: own) }
            if a.role == "AXWindow" || a.role == "AXApplication" { return "" }
            p = a.parent
        }
        return ""
    }
}

/// A node of the accessibility tree as the context rules read it: AXNode
/// in the client, a small fake tree in tests.
public protocol ContextNode {
    var role: String { get }
    var subrole: String { get }
    var title: String { get }
    var label: String { get }
    var value: String? { get }
    var children: [Self] { get }
    var parent: Self? { get }
}
