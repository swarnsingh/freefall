import Foundation

/// A typed or spoken reply to a question the bar asked.
public enum BarAnswer: Equatable, Sendable {
    case yes, no
    /// Not a yes or a no: the bar says what it is waiting for and keeps asking.
    case unclear

    private static let yesWords: Set<String> = ["yes", "y", "yeah", "yep", "yup", "ok", "okay", "sure", "do it", "go ahead", "confirm", "proceed"]
    private static let noWords: Set<String> = ["no", "n", "nope", "nah", "cancel", "stop", "don't", "dont", "do not", "never mind", "nevermind"]

    /// Only a whole reply counts: "yes but not the first one" is unclear, so
    /// it never approves anything by accident.
    public static func read(_ text: String) -> BarAnswer {
        let cleaned = text.lowercased()
            .trimmingCharacters(in: .whitespacesAndNewlines.union(.punctuationCharacters))
        if yesWords.contains(cleaned) { return .yes }
        if noWords.contains(cleaned) { return .no }
        return .unclear
    }
}
