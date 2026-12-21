import Foundation
import Testing
@testable import FreefallCore

/// Moving the mouse pauses a task; it resumes once the pointer is still,
/// unless the user clicked, typed, scrolled or dragged (took over).
@Suite struct PauseOnMoveTests {
    func input(_ kind: ObservedInput.Kind, _ t: Double) -> ObservedInput {
        ObservedInput(kind: kind, keyCode: kind == .keyDown ? 0 : nil, userData: 0, time: t, x: 10 * t, y: 0, flags: nil)
    }

    /// Feed `events` into an arbiter after a pause at t=1, then poll the
    /// watch every 0.2 s as ClientSession's timer does, up to `until`.
    func firstStep(_ events: [ObservedInput], until: Double = 5) -> (ResumeWatch.Step, Double) {
        var arbiter = InputArbiter()
        let watch = ResumeWatch(since: 1.0)
        // The motion that paused the task, just before the pause.
        var pending = ([input(.mouseMove, 0.95)] + events).sorted { $0.time < $1.time }
        var now = 1.0
        while now <= until {
            while let e = pending.first, e.time <= now {
                _ = arbiter.observe(e, agentBusy: false)
                pending.removeFirst()
            }
            let step = watch.step(now: now, lastDeliberate: arbiter.lastDeliberate,
                                  idle: arbiter.idleFor(now: now), stopped: false)
            if step != .wait { return (step, now) }
            now += 0.2
        }
        return (.wait, now)
    }

    @Test func moveThenStillResumesAfterAboutASecond() {
        let (step, at) = firstStep([input(.mouseMove, 1.0), input(.mouseMove, 1.3), input(.mouseMove, 1.6)])
        #expect(step == .resume)
        #expect(at >= 2.6 && at < 3.0)
    }

    @Test func moveThenClickThenStillNeverResumes() {
        let (step, _) = firstStep([input(.mouseMove, 1.1), input(.mouseDown, 1.5), input(.mouseUp, 1.6)])
        #expect(step == .cancel)
    }

    @Test func moveThenTypingNeverResumes() {
        let (step, _) = firstStep([input(.mouseMove, 1.1), input(.keyDown, 1.4)])
        #expect(step == .cancel)
    }

    @Test func keepMovingKeepsWaitingThenGivesUp() {
        var watch = ResumeWatch(since: 0)
        watch.giveUpAfter = 45
        #expect(watch.step(now: 10, lastDeliberate: nil, idle: 0.1, stopped: false) == .wait)
        #expect(watch.step(now: 46, lastDeliberate: nil, idle: 5, stopped: false) == .cancel)
    }

    @Test func stoppedCancels() {
        #expect(ResumeWatch(since: 0).step(now: 1, lastDeliberate: nil, idle: 5, stopped: true) == .cancel)
    }

    @Test func aClickBeforeThePauseDoesNotCancel() {
        #expect(ResumeWatch(since: 5).step(now: 7, lastDeliberate: 4, idle: 1.5, stopped: false) == .resume)
    }
}
