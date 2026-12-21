import Foundation

/// Capture can go quiet without the system saying so (seen with an app-only
/// Private capture after a small popup window opened): no frame and no
/// error, so the brain waits on a picture that never comes and the next
/// command fails with "waiting for a fresh frame". The capturer sends at
/// least one frame a second (its heartbeat), so a long silence means a
/// stalled stream: restart it, like a stream the system stopped.
public enum CaptureWatchdog {
    /// Seconds without a frame before a restart. Well above the 1 s heartbeat.
    public static let stallAfter: TimeInterval = 5

    public static func shouldRestart(capturing: Bool, lastFrameAt: Date?, startedAt: Date?, now: Date,
                                     held: Bool, asleep: Bool, restartPending: Bool) -> Bool {
        guard capturing, !held, !asleep, !restartPending else { return false }
        // No frame yet: count from the start, so a capture that never sends
        // is restarted too (startup itself can take a few seconds).
        guard let since = lastFrameAt ?? startedAt else { return false }
        return now.timeIntervalSince(since) >= (lastFrameAt == nil ? stallAfter * 2 : stallAfter)
    }
}
