import Foundation

/// What the user is shown before saying yes: who and what, read from the real
/// window at the moment of the question, not from what the model says about it.
/// Held in memory only while the question or its yes is open; never sent.
public struct ReviewDetails: Equatable, Sendable {
    public enum Kind: Int, Sendable, Comparable {
        case to, cc, bcc, subject, message, other
        public static func < (a: Kind, b: Kind) -> Bool { a.rawValue < b.rawValue }

        static let names: [Kind: Set<String>] = [
            .to: ["to", "to recipients", "recipient", "recipients", "send to", "an", "à", "para", "a"],
            .cc: ["cc", "cc recipients", "kopie", "copie"],
            .bcc: ["bcc", "bcc recipients", "cci", "blindkopie"],
            .subject: ["subject", "add a subject", "betreff", "objet", "asunto", "oggetto"],
            .message: ["message", "message body", "body", "message text", "nachricht", "mensaje", "messaggio"],
        ]

        static func of(_ name: String) -> Kind {
            let n = name.lowercased().trimmingCharacters(in: .whitespacesAndNewlines.union(CharacterSet(charactersIn: ":")))
            return names.first { $0.value.contains(n) }?.key ?? .other
        }
    }

    public struct Row: Equatable, Sendable {
        public var kind: Kind
        public var name: String
        public var value: String
        public init(kind: Kind, name: String, value: String) { (self.kind, self.name, self.value) = (kind, name, value) }
    }

    public var rows: [Row] = []
    /// Email addresses written anywhere in the dialog or window.
    public var addresses: [String] = []
    /// The name of the button or field the step lands on.
    public var target = ""
    public init() {}

    static let maxRows = 7

    /// A text field with something in it.
    mutating func add(role: String, name: String, value: String) {
        let v = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !v.isEmpty, role != "AXSearchField", rows.count < Self.maxRows else { return }
        let n = name.trimmingCharacters(in: .whitespacesAndNewlines)
        let kind = n.isEmpty && role == "AXTextArea" ? .message : Kind.of(n)
        let shown = switch kind {
        case .to: "To"
        case .cc: "Cc"
        case .bcc: "Bcc"
        case .subject: "Subject"
        case .message: "Message"
        case .other: n.isEmpty ? "Text" : n
        }
        rows.append(Row(kind: kind, name: shown, value: v))
    }

    private static let address = try? NSRegularExpression(pattern: #"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}"#, options: .caseInsensitive)

    mutating func scan(_ text: String) {
        guard text.contains("@"), addresses.count < 20, let re = Self.address else { return }
        let t = String(text.prefix(4000))
        for m in re.matches(in: t, range: NSRange(t.startIndex..., in: t)) {
            guard let r = Range(m.range, in: t) else { continue }
            let a = String(t[r])
            if !addresses.contains(where: { $0.caseInsensitiveCompare(a) == .orderedSame }) { addresses.append(a) }
        }
    }

    public func first(_ kind: Kind) -> String? { rows.first { $0.kind == kind }?.value }

    /// Plain words for what is different now from what was approved.
    public static func change(from old: ReviewDetails, to new: ReviewDetails?) -> String {
        guard let new else { return "That window is gone or changed so much that I can't check it." }
        func all(_ d: ReviewDetails, _ k: Kind) -> [String] { d.rows.filter { $0.kind == k }.map(\.value) }
        if all(old, .to) != all(new, .to) || old.addresses != new.addresses {
            let now = new.first(.to) ?? new.addresses.first { !old.addresses.contains($0) }
            return now.map { "The recipient is now \($0.prefix(80)), not who you approved." } ?? "The recipient changed after you approved it."
        }
        for (k, name) in [(Kind.cc, "Cc"), (.bcc, "Bcc"), (.subject, "subject"), (.message, "message")] where all(old, k) != all(new, k) {
            return "The \(name) changed after you approved it."
        }
        return "Something in that window changed after you approved it."
    }
}

/// The card: a question, what it is about, and two buttons. It starts on
/// Cancel, and running out of time is a no.
public struct ReviewCard: Equatable, Sendable {
    public var title: String
    public var rows: [ReviewDetails.Row] = []
    /// What the card could not read, said plainly.
    public var warning: String?
    public var approve: String
    /// The end of "It never … by itself."
    public var never: String

    public init(title: String, rows: [ReviewDetails.Row] = [], warning: String? = nil, approve: String, never: String) {
        self.title = title
        self.rows = rows
        self.warning = warning
        self.approve = approve
        self.never = never
    }

    static let sendWords: Set<String> = [
        "send", "send now", "send message", "send email", "send mail", "reply", "reply all", "forward", "post", "publish", "tweet",
        "senden", "envoyer", "enviar", "invia", "submit", "share",
    ]

    public static func clip(_ s: String, _ n: Int) -> String { s.count <= n ? s : s.prefix(n - 1).trimmingCharacters(in: .whitespaces) + "…" }

    /// "Sam Rao" from `Sam Rao <sam@example.com>`; "3 people" for several.
    static func who(_ to: String) -> String {
        let people = to.split(whereSeparator: { ",;\n".contains($0) }).map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
        if people.count > 1 { return "\(people.count) people" }
        let one = people.first ?? to
        let name = one.split(separator: "<").first.map { $0.trimmingCharacters(in: CharacterSet(charactersIn: " \"")) } ?? ""
        return clip(name.isEmpty ? one : name, 28)
    }

    /// `line`: the step the yes is for; nil for a question that is not about
    /// one (the summary is then the question). `details`: read from the window.
    public static func make(line: String?, summary: String, details: ReviewDetails? = nil) -> ReviewCard {
        guard let line else {
            let q = summary.hasSuffix(".") || summary.contains("?") ? summary : summary + "?"
            return ReviewCard(title: q, approve: "Yes, go ahead", never: "goes ahead")
        }
        let d = details ?? ReviewDetails()
        let rows = d.rows.enumerated().sorted { ($0.element.kind, $0.offset) < ($1.element.kind, $1.offset) }.map(\.element)
        // The brain says when a button closes a tab or window or quits an app.
        for what in ["tab", "window"] where summary.hasSuffix("(closes a \(what))") {
            return ReviewCard(title: "Close this \(what)?", approve: "Close it", never: "closes")
        }
        if summary.hasSuffix("(closes the app)") { return ReviewCard(title: "Quit this app?", approve: "Quit it", never: "quits") }
        let words = line.split(separator: " ", maxSplits: 1).map(String.init)
        let verb = words.first?.lowercased() ?? "", rest = words.count > 1 ? words[1] : ""
        let target = clip(d.target.trimmingCharacters(in: .whitespacesAndNewlines), 40)
        let mail = d.first(.to) != nil || d.first(.subject) != nil
        let isKey = verb == "press" && !rest.hasPrefix("#")
        let sends = sendWords.contains(target.lowercased()) || (isKey && rest.lowercased().contains("return") && mail)

        if sends {
            var c = ReviewCard(title: mail ? "Send this email?" : "Send this?", rows: rows, approve: "Send", never: "sends")
            if let to = d.first(.to) {
                c.approve = "Send to \(who(to))"
            } else {
                c.warning = "I can't read who this goes to. Check it in the window first."
                if !d.addresses.isEmpty {
                    let more = d.addresses.count > 3 ? " and \(d.addresses.count - 3) more" : ""
                    c.rows.insert(.init(kind: .to, name: "Addresses seen", value: d.addresses.prefix(3).joined(separator: ", ") + more), at: 0)
                }
            }
            return c
        }
        switch verb {
        case "open": return ReviewCard(title: "Open \(clip(rest, 80))?", approve: "Open it", never: "opens")
        case "press" where isKey:
            let keys = rest.lowercased()
            if keys.contains("cmd+q") { return ReviewCard(title: "Quit this app?", approve: "Quit it", never: "quits") }
            if keys.contains("cmd"), keys.hasSuffix("+w") { return ReviewCard(title: "Close this window?", approve: "Close it", never: "closes") }
            let on = target.isEmpty ? "" : " on “\(target)”"
            return ReviewCard(title: "Press \(clip(rest, 30))\(on)?", rows: rows, approve: "Press \(clip(rest, 20))", never: "presses")
        case "type":
            let text = rest.trimmingCharacters(in: CharacterSet(charactersIn: "\""))
            return ReviewCard(title: "Type this here?", rows: [.init(kind: .message, name: "Text", value: text)] + rows, approve: "Type it", never: "types")
        default:
            if target.isEmpty { return ReviewCard(title: clip(summary, 120) + "?", rows: rows, approve: "Yes, do it", never: "goes ahead") }
            return ReviewCard(title: "Press “\(target)”?", rows: rows, approve: "Press “\(clip(target, 20))”", never: "presses")
        }
    }

    /// Read out when the card appears.
    public var spoken: String {
        ([title] + rows.map { "\($0.name): \(ReviewCard.clip($0.value, 200))" } + [warning].compactMap { $0 }).joined(separator: " ")
    }
}
