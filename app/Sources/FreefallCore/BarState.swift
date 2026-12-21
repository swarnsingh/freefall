import Foundation

/// What the new bar shows. One state at a time; `BarState.reduce` is the only
/// place that decides how one becomes another, so the rules are tested apart
/// from any view. See docs/mockups/new-bar.html.
public enum BarState: Equatable, Sendable {
    /// A small pill at the bottom of the screen.
    case resting
    /// The command bar is open and the user is typing.
    case composing
    /// The microphone is open; the user's words appear live.
    case listening
    /// A task is running (its id is the brain's task id).
    case working(taskID: String)
    /// A critical action waits for a spoken or typed yes or no.
    case awaitingAnswer(BarPrompt)
    /// The task ended well: what happened and how long it took.
    case answered(BarSummary)
    /// The task could not finish: one plain sentence.
    case error(String)
}

/// A question the brain put to the user (a critical action or a choice).
public struct BarPrompt: Equatable, Sendable {
    public var id: String
    public var text: String
    /// Seconds the user has to answer; no answer counts as no.
    public var seconds: Int
    /// The task to go back to once it is answered.
    public var taskID: String
    public init(id: String, text: String, seconds: Int = 45, taskID: String) {
        self.id = id
        self.text = text
        self.seconds = seconds
        self.taskID = taskID
    }
}

public struct BarSummary: Equatable, Sendable {
    public var text: String
    /// "instant", "skill" or "planner": which way it was done.
    public var how: String
    public var seconds: Double
    public init(text: String, how: String = "planner", seconds: Double = 0) {
        self.text = text
        self.how = how
        self.seconds = seconds
    }
}

extension BarSummary {
    /// What a finished task says it did: the last note the brain wrote for THAT task
    /// (its own result line), never the request title and never another task's answer.
    /// Empty when the task left no result, and the bar then shows only "Done".
    public static func resultText(notes: [String]) -> String {
        notes.reversed().first { n in
            let t = n.trimmingCharacters(in: .whitespacesAndNewlines)
            return !t.isEmpty && !t.hasPrefix("Using skill")
        }?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
    }
}

public enum BarEvent: Equatable, Sendable {
    case clickPill  // or the hotkey
    case micOrWake
    case escape
    case submit(taskID: String)
    case ask(BarPrompt)
    /// The user said or typed yes, no, a choice, or the time ran out.
    case answer
    case done(BarSummary)
    case failed(String)
    /// Stop, or Escape twice.
    case stop
    /// Eight seconds with nothing happening.
    case idle
}

extension BarState {
    /// Seconds a finished or failed result stays before the bar rests again.
    public static let resultSeconds: Double = 8

    /// The next state. An event that does not apply in a state leaves it as it is.
    public static func reduce(_ state: BarState, _ event: BarEvent) -> BarState {
        // Stop applies everywhere: back to resting, or "Stopped" when a task was running.
        if event == .stop {
            switch state {
            case .working, .awaitingAnswer:
                return .answered(BarSummary(text: "Stopped", how: "stopped"))
            default:
                return .resting
            }
        }
        switch (state, event) {
        case (.resting, .clickPill):
            return .composing
        case (.resting, .micOrWake):
            return .listening
        case (.composing, .micOrWake):
            return .listening
        case (.composing, .escape), (.listening, .escape):
            return .resting
        case (.composing, .submit(let id)), (.listening, .submit(let id)):
            return .working(taskID: id)
        case (.working, .ask(let prompt)):
            return .awaitingAnswer(prompt)
        case (.awaitingAnswer(let prompt), .answer):
            return .working(taskID: prompt.taskID)
        case (.working, .done(let summary)):
            return .answered(summary)
        case (.working, .failed(let message)), (.awaitingAnswer, .failed(let message)):
            return .error(message)
        case (.answered, .idle), (.error, .idle):
            return .resting
        // A new request can start straight from a result.
        case (.answered, .clickPill), (.error, .clickPill):
            return .composing
        case (.answered, .micOrWake), (.error, .micOrWake):
            return .listening
        default:
            return state
        }
    }
}
