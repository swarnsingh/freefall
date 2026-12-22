import AppKit
import Testing
@testable import FreefallApp
@testable import FreefallClient
@testable import FreefallCore

/// The orb, its label, the bar and Stop, with sessions that are never started.
@MainActor
struct OrbTests {
    func wired() -> (AppState, ClientSession, OrbModel) {
        let (state, s) = OldAnswerTests().wired()
        state.status = .connected
        state.brainSession = "s"
        return (state, s, OrbModel(state: state))
    }

    func task(_ id: String, _ st: String, _ s: ClientSession, title: String = "Plan the Agra trip") {
        s.events.task(TaskUpdated(taskID: id, state: st, title: title))
    }

    func label(_ m: OrbModel) -> OrbLabel? {
        m.refresh()
        return m.label
    }

    @Test func theLabelFollowsAJobToItsEnd() {
        let (_, s, m) = wired()
        #expect(label(m) == nil)
        task("1", "active", s)
        #expect(label(m) == OrbLabel("Plan the Agra trip", .working, canStop: true))
        task("1", "done", s)
        #expect(label(m)?.text == "Done")
    }

    @Test func anUnconfirmedOrFailedJobIsNeverDoneOrStopped() {
        let (state, s, _) = wired()
        for (i, (code, want)) in [("unverified", OrbLabel.Ending.unconfirmed), ("max_turns", .failed), ("error", .failed)].enumerated() {
            task("\(i)", "active", s)
            #expect(state.ending == nil)
            s.events.error(ErrorEvent(code: code, message: "why"))
            task("\(i)", "stopped", s)
            #expect(state.ending == want, "\(code)")
        }
        task("9", "active", s)  // the last job's problem is not this one's
        task("9", "stopped", s)
        #expect(state.ending == .asked)
    }

    @Test func stopEndsAJobAndSaysStopped() {
        let (state, s, m) = wired()
        task("1", "active", s)
        m.stop()
        #expect(state.ending == .stopped)
        task("1", "stopped", s)
        #expect(state.ending == .stopped)
    }

    @Test func stopAnswersAnOpenQuestionWithNo() {
        let (state, s, m) = wired()
        task("1", "active", s)
        var answers: [Bool] = []
        state.overlay.model.onConfirm = { _, yes in answers.append(yes) }
        state.overlay.model.requestConfirm(id: "c", summary: "Send the email", countdown: 30)
        #expect(label(m)?.text == "Waiting for your yes")
        m.stop()
        #expect(answers == [false])
        #expect(state.overlay.model.confirm == nil)
    }

    @Test func stopDropsARequestStillWaitingForTheBrain() {
        let (state, _, m) = wired()
        state.session = nil
        state.status = .connecting
        state.pendingText = ["send it"]
        #expect(label(m) == OrbLabel("Starting", .working, canStop: true))
        m.stop()
        #expect(state.pendingText.isEmpty)
    }

    @Test func stopEndsLiveOnlyWhenNoJobRuns() {
        let (state, s, m) = wired()
        state.live = true
        task("1", "active", s)
        m.stop()
        #expect(state.live)
        task("1", "stopped", s)
        m.stop()
        #expect(!state.live)
    }

    /// Words typed while a question is open answer it or wait: never a new request, never a yes by accident.
    @Test func theBarDoesNotTurnOtherWordsIntoAYes() {
        let (state, s, m) = wired()
        task("1", "active", s)
        var answers: [Bool] = []
        state.overlay.model.onConfirm = { _, yes in answers.append(yes) }
        var now = 100.0
        state.overlay.model.clock = { now }
        state.overlay.model.injectedReason = { nil }
        state.overlay.model.requestConfirm(id: "c", summary: "Send the email", countdown: 30)
        now += 1
        m.open()
        m.draft = "yes but not to Sam"
        m.submit()
        #expect(answers.isEmpty && m.hint != nil && m.barOpen)
        m.draft = "no"
        m.submit()
        #expect(answers == [false] && !m.barOpen)
    }

    @Test func theOrbComesByItselfWhileSomethingRuns() {
        #expect(OrbController.shows(onboarded: true, keep: true, busy: false, open: false))
        #expect(!OrbController.shows(onboarded: true, keep: false, busy: false, open: false))
        #expect(OrbController.shows(onboarded: true, keep: false, busy: true, open: false))
        #expect(OrbController.shows(onboarded: false, keep: true, busy: true, open: false))
        #expect(!OrbController.shows(onboarded: false, keep: true, busy: false, open: false))
    }

    /// The window: the user's app stays active, the model does not see it, and
    /// a click Freefall makes for a job cannot pass through it.
    @Test func theOrbWindowKeepsToItsRules() {
        _ = NSApplication.shared
        let p = OrbPanel()
        #expect(p.styleMask.contains(.nonactivatingPanel) && p.canBecomeKey && !p.canBecomeMain)
        #expect(p.sharingType == .none)
        #expect(!p.ignoresMouseEvents)
        #expect(!OwnWindows.snapshot().clickThrough.contains(p.windowNumber))
    }

    @Test func theDropLeavesTheOrbToWorkAndComesBack() {
        let m = BuddyModel()
        m.home = CGPoint(x: 700, y: 60)
        #expect(!m.away)
        m.fly(to: CGPoint(x: 200, y: 500))
        #expect(m.away)
        var t = BuddyModel.now
        for _ in 0..<600 where m.away { t += 1.0 / 60; m.advance(pointer: .zero, now: t) }
        #expect(!m.away)
        #expect(m.pose.tip == CGPoint(x: 700, y: 60))
    }
}
