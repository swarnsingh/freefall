import CoreGraphics
import Foundation
import Testing
@testable import FreefallApp
@testable import FreefallClient
@testable import FreefallCore

/// An answer belongs to one request. Sessions here are never started.
@MainActor
struct OldAnswerTests {
    func wired() -> (AppState, ClientSession) {
        let state = onboardingState()
        let s = ClientSession(config: SessionConfig())
        state.session = s
        state.wire(s)
        return (state, s)
    }

    @Test func anAnswerDrawnOnScreenRetiresTheOneInTheBar() {
        let (state, s) = wired()
        s.events.say("the old answer")
        #expect(state.answer == "the old answer")
        s.events.guide(GuideMark(kind: "box"))
        #expect(state.answer == "the old answer")  // a box is not an answer
        s.events.guide(GuideMark(kind: "answer"))
        #expect(state.answer == nil)
    }

    @Test func aStopRetiresTheAnswer() {
        let (state, s) = wired()
        s.events.say("the old answer")
        s.userStop()
        #expect(state.answer == nil && state.overlay.model.bubble == nil)
        s.say("still on its way")
        #expect(state.answer == nil)
    }
}

/// Stage 1 trials: many requests in one session, ended in different ways. The
/// card and the bar never show an answer to an earlier one.
/// FREEFALL_TRIALS sets the number of rounds (default 5).
@MainActor
struct OldAnswerTrialTests {
    @Test func noRoundShowsAnEarlierAnswer() {
        let rounds = ProcessInfo.processInfo.environment["FREEFALL_TRIALS"].flatMap(Int.init) ?? 5
        let (state, s) = OldAnswerTests().wired()
        for i in 0..<rounds {
            let old = "answer \(i)"
            s.events.say(old)
            #expect(state.answer == old, "round \(i): the answer never showed, so nothing was tested")
            switch i % 3 {
            case 0:
                s.userStop()
                s.say(old)  // it arrives once more, late
            case 1: s.events.guide(GuideMark(kind: "answer"))
            default: s.events.say("answer \(i) again")
            }
            #expect(state.answer != old, "round \(i)")
            #expect(i % 3 != 0 || state.overlay.model.bubble == nil, "round \(i)")
        }
    }
}
