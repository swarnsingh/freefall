import Testing
@testable import FreefallCore

@Suite struct LiveResumeTests {
    @Test func liveClosedByADropComesBackOn() {
        #expect(LiveResume.afterReconnect(liveNow: false, onBeforeDrop: true, allowed: true) == .resume)
    }

    @Test func liveStillOnStartsOnTheNewSession() {
        #expect(LiveResume.afterReconnect(liveNow: true, onBeforeDrop: false, allowed: true) == .keep)
    }

    @Test func voiceThatMustStayOnThisMacEndsOrStaysOff() {
        #expect(LiveResume.afterReconnect(liveNow: true, onBeforeDrop: false, allowed: false) == .off)
        #expect(LiveResume.afterReconnect(liveNow: false, onBeforeDrop: true, allowed: false) == .nothing)
    }

    @Test func liveThatWasOffStaysOff() {
        #expect(LiveResume.afterReconnect(liveNow: false, onBeforeDrop: false, allowed: true) == .nothing)
    }

    @Test func outOfUsageGetsItsOwnShortLine() {
        let msg = "Claude and ChatGPT are out of usage for now. Try again after 12:16 AM. Quick commands still work."
        let n = CompanionNotice.error(code: "error", message: msg)
        #expect(n.short == "Out of model usage for now")
        #expect(n.full == msg)  // the brain already said when; nothing added
    }
}
