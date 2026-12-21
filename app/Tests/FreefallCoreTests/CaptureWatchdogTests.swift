import Foundation
import Testing
@testable import FreefallCore

@Suite struct CaptureWatchdogTests {
    let t0 = Date(timeIntervalSince1970: 1000)

    func check(last: Double?, now: Double, capturing: Bool = true, held: Bool = false, asleep: Bool = false,
               pending: Bool = false) -> Bool {
        CaptureWatchdog.shouldRestart(capturing: capturing, lastFrameAt: last.map { t0.addingTimeInterval($0) },
                                      startedAt: t0, now: t0.addingTimeInterval(now),
                                      held: held, asleep: asleep, restartPending: pending)
    }

    @Test func aSilentStreamIsRestarted() {
        #expect(!check(last: 10, now: 14))
        #expect(check(last: 10, now: 15.5))
    }

    @Test func aCaptureThatNeverSendsGetsLongerToStart() {
        #expect(!check(last: nil, now: 6))
        #expect(check(last: nil, now: 11))
    }

    @Test func heldAsleepPendingOrOffIsLeftAlone() {
        #expect(!check(last: 0, now: 60, held: true))  // password field on screen: frames held on purpose
        #expect(!check(last: 0, now: 60, asleep: true))
        #expect(!check(last: 0, now: 60, pending: true))
        #expect(!check(last: 0, now: 60, capturing: false))
    }
}
