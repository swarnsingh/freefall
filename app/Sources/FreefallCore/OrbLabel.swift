import CoreGraphics
import Foundation

/// The words under the orb: what Freefall is doing now, or how the last job
/// ended. One place decides, from facts the app already has, so the rules are
/// tested apart from any view. It never says "Done" for a job that was not
/// confirmed, and it never says "Stopped" for one that failed.
public struct OrbLabel: Equatable, Sendable {
    public enum Tone: Equatable, Sendable { case listening, working, waiting, done, stopped, problem }

    /// How a job ended.
    public enum Ending: Equatable, Sendable {
        case done
        /// The user stopped it.
        case stopped
        /// It ran to its end, but nothing on the screen confirms it.
        case unconfirmed
        case failed
        /// It ended on a question to the user.
        case asked

        /// The brain sends "stopped" for every job that is not done; what came
        /// with it says which kind. `problem`: the code of the error the brain
        /// sent for this job, if any.
        public static func of(state: String, stoppedByUser: Bool, problem: String?) -> Ending? {
            switch state {
            case "done": return .done
            case "stopped":
                if stoppedByUser { return .stopped }
                guard let problem else { return .asked }
                return problem == "unverified" ? .unconfirmed : .failed
            default: return nil
            }
        }

        var words: (String, Tone) {
            switch self {
            case .done: return ("Done", .done)
            case .stopped: return ("Stopped", .stopped)
            case .unconfirmed: return ("Could not confirm it", .problem)
            case .failed: return ("Could not finish", .problem)
            case .asked: return ("Has a question for you", .waiting)
            }
        }
    }

    public struct Facts: Equatable, Sendable {
        public var waitingForYes = false
        public var listening = false
        public var connected = false
        public var connecting = false
        /// A request waits for the brain to start.
        public var queued = false
        public var job: String?
        public var thinking = false
        public var live = false
        public var ending: Ending?
        /// A short line about something wrong, or "Stopped. Check the last step".
        public var notice: String?
        public init() {}
    }

    public var text: String
    public var tone: Tone
    /// Something is running that Stop ends.
    public var canStop: Bool

    public init(_ text: String, _ tone: Tone, canStop: Bool) { (self.text, self.tone, self.canStop) = (text, tone, canStop) }

    /// Seconds an ending stays under the orb.
    public static let endingSeconds = 6.0

    /// nil: nothing is going on, and the orb stands alone.
    public static func now(_ f: Facts) -> OrbLabel? {
        if f.waitingForYes { return OrbLabel("Waiting for your yes", .waiting, canStop: true) }
        if f.listening { return OrbLabel("Listening", .listening, canStop: true) }
        if f.connected, let job = f.job {
            let name = job.trimmingCharacters(in: .whitespacesAndNewlines)
            return OrbLabel(name.isEmpty ? "Working" : name, .working, canStop: true)
        }
        if f.queued && (f.connecting || f.connected) { return OrbLabel("Starting", .working, canStop: true) }
        if let n = f.notice, !n.isEmpty { return OrbLabel(n, .problem, canStop: f.live) }
        if let e = f.ending {
            let (words, tone) = e.words
            return OrbLabel(words, tone, canStop: f.live)
        }
        if f.connected && f.thinking { return OrbLabel("Thinking", .working, canStop: true) }
        if f.live { return OrbLabel("Live is on", .listening, canStop: true) }
        return nil
    }
}

/// Where the orb rests at the top of the screen (Settings > General).
public enum OrbPlace: String, CaseIterable, Sendable {
    case left, center, right
    public var title: String { self == .left ? "Left" : self == .center ? "Centre" : "Right" }

    /// The window's frame for its size: top edge fixed, so it grows downward.
    /// Screen coordinates (origin bottom-left); always inside `visible`.
    public func frame(size: CGSize, visible: CGRect, margin: CGFloat = 6) -> CGRect {
        let w = min(size.width, visible.width), h = min(size.height, visible.height)
        let x: CGFloat
        switch self {
        case .left: x = visible.minX + margin
        case .center: x = visible.midX - w / 2
        case .right: x = visible.maxX - margin - w
        }
        return CGRect(x: max(visible.minX, min(x, visible.maxX - w)), y: max(visible.minY, visible.maxY - margin - h), width: w, height: h)
    }
}
