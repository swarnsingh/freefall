/// What Live does when the session to the brain comes back. The app closes
/// the mic when the connection drops (no audio into nothing); a brain that
/// restarts (a settings change, a crash) must not leave Live off for good.
public enum LiveResume: Equatable, Sendable {
    case keep  // Live is still on: start it on the new session
    case resume  // it was on before the drop: turn it back on
    case off  // it may not run now (voice must stay on this Mac): end it
    case nothing

    /// `liveNow`: Live is on in the app. `onBeforeDrop`: it was on when the
    /// connection dropped and the user has not turned it off since.
    /// `allowed`: the chosen Live model may run (local, or the voice may leave this Mac).
    public static func afterReconnect(liveNow: Bool, onBeforeDrop: Bool, allowed: Bool) -> LiveResume {
        if liveNow { return allowed ? .keep : .off }
        if onBeforeDrop { return allowed ? .resume : .nothing }
        return .nothing
    }
}
