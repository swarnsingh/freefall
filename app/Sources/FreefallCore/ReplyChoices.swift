import Foundation

/// Short answers the user can press under a question. Only what is plainly
/// there is offered; anything else gets "Reply", which opens the bar.
public enum ReplyChoices {
    static let yesNo: Set<String> = ["do", "does", "did", "should", "shall", "can", "could", "may", "would", "will", "is", "are", "has", "have"]

    /// The brain's line when the user took over a running job (session.py TOOK_OVER).
    public static let tookOver = "You took over, so I paused this job."

    /// The brain's line when the last step got no yes (session.py READY).
    public static let ready = "It is ready, but I did not do the last step. Check it, change what you like, then say go ahead."

    /// - Returns: what the user can press, and the text without those lines.
    public static func of(_ text: String) -> (text: String, choices: [String]) {
        guard text.contains("?") else { return (text, []) }
        var kept: [String] = [], items: [String] = []
        for line in text.components(separatedBy: "\n") {
            let t = line.trimmingCharacters(in: .whitespaces)
            if let r = t.range(of: #"^(\d{1,2}[.)]|[-*•])\s+"#, options: .regularExpression) {
                items.append(t[r.upperBound...].replacingOccurrences(of: "**", with: "").trimmingCharacters(in: .whitespaces))
            } else {
                kept.append(line)
            }
        }
        if (2...4).contains(items.count), items.allSatisfy({ !$0.isEmpty && $0.count <= 40 }), Set(items).count == items.count {
            return (kept.joined(separator: "\n").trimmingCharacters(in: .whitespacesAndNewlines), items)
        }
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard items.isEmpty, trimmed.hasSuffix("?") else { return (text, []) }
        let last = trimmed.dropLast().split(whereSeparator: { ".!?\n".contains($0) }).last.map { $0.trimmingCharacters(in: .whitespaces).lowercased() } ?? ""
        let words = last.split(whereSeparator: { !$0.isLetter && $0 != "'" }).map(String.init)
        // "This one or that one?" is not a yes or no.
        guard let first = words.first, yesNo.contains(first), !words.contains("or") else { return (text, []) }
        return (text, ["Yes", "No"])
    }
}

/// Which button of a card the keyboard is on. Every card starts on its first
/// button, and on a review that is Cancel.
public struct CardKeys: Equatable, Sendable {
    public enum Key: Sendable { case next, back, press, escape, other }
    public enum Outcome: Equatable, Sendable { case moved, press(Int), close, ignored }
    public var focus = 0
    public init() {}

    /// Typing that was meant for another app goes nowhere, and puts the
    /// keyboard back on the first button: only choosing the yes and then
    /// pressing it, with nothing in between, presses it.
    public mutating func handle(_ key: Key, count: Int, repeated: Bool = false) -> Outcome {
        guard count > 0 else { return key == .escape ? .close : .ignored }
        switch key {
        case .next: if !repeated { focus = (focus + 1) % count }; return .moved
        case .back: if !repeated { focus = (focus + count - 1) % count }; return .moved
        case .press: return repeated ? .ignored : .press(min(focus, count - 1))
        case .escape: return .close
        case .other: focus = 0; return .ignored
        }
    }
}
