import AppKit
import Testing
@testable import FreefallApp
@testable import FreefallClient
@testable import FreefallCore

/// The dark cards, with sessions that are never started.
@MainActor
struct OrbCardTests {
    final class Box { var t = 100.0; var answers: [Bool] = [] }

    func wired() -> (AppState, ClientSession, CardModel, Box) {
        let (state, s) = OldAnswerTests().wired()
        state.status = .connected
        state.brainSession = "s"
        let b = Box(), m = state.overlay.model
        m.clock = { b.t }
        m.injectedReason = { nil }
        m.onConfirm = { _, ok in b.answers.append(ok) }
        return (state, s, CardModel(state: state), b)
    }

    let mail = ReviewCard(title: "Send this email?", rows: [], approve: "Send to Sam Rao", never: "sends")

    func ask(_ state: AppState, _ m: CardModel, id: String = "1") {
        state.overlay.model.requestConfirm(id: id, summary: "press #4", countdown: 40, card: mail)
        m.refresh()
    }

    func job(_ s: ClientSession, _ id: String, code: String?) {
        s.events.task(TaskUpdated(taskID: id, state: "active", title: "t"))
        if let code { s.events.error(ErrorEvent(code: code, message: "why")) }
        s.events.task(TaskUpdated(taskID: id, state: "stopped", title: "t"))
    }

    @Test func anAnswerLeavesButAQuestionStays() {
        let (state, _, card, _) = wired()
        var work: [(Double, DispatchWorkItem)] = []
        var reading = true
        card.later = { work.append(($0, $1)) }
        card.beingRead = { reading }
        state.answer = "It is Tokyo."
        card.refresh()
        #expect(card.card == .answer("It is Tokyo.", choices: []) && work.count == 1 && work[0].0 == 8)
        work[0].1.perform()  // the pointer is on it: it stays
        #expect(card.card != nil && work.count == 2)
        reading = false
        work[1].1.perform()
        #expect(card.card == nil && state.answer == "It is Tokyo.")  // the bar still has it
        state.answer = "Which one?"
        card.refresh()
        #expect(card.card != nil && work.count == 2)
    }

    @Test func aTakeoverOffersContinueAndStaysUntilAnswered() {
        let (state, _, card, _) = wired()
        var work = 0
        card.later = { _, _ in work += 1 }
        state.answer = ReplyChoices.tookOver
        card.refresh()
        #expect(card.choices.map(\.title) == ["Continue"] && work == 0)
        state.answer = ReplyChoices.ready
        card.refresh()
        #expect(card.choices.map(\.title) == ["Go ahead"] && work == 0)
        // The brain says exactly these lines (server/session.py TOOK_OVER, READY).
        #expect(ReplyChoices.ready == "It is ready, but I did not do the last step. Check it, change what you like, then say go ahead.")
        #expect(ReplyChoices.tookOver == "You took over, so I paused this job.")
    }

    @Test func returnOnAFreshReviewCancels() {
        let (state, _, m, b) = wired()
        ask(state, m)
        #expect(m.choices.map(\.title) == ["Cancel", "Send to Sam Rao"])
        b.t += 5
        #expect(m.key(code: 36) && b.answers == [false] && m.card == nil)
    }

    @Test func tabThenReturnApprovesButNotAtOnce() {
        let (state, _, m, b) = wired()
        ask(state, m)
        _ = m.key(code: 48)
        _ = m.key(code: 36)  // in the first half second
        #expect(b.answers.isEmpty && m.card?.isReview == true)
        b.t += 2
        _ = m.key(code: 36)
        #expect(b.answers == [true] && m.card == nil)
    }

    @Test func wordsMeantForAnotherAppNeverApprove() {
        let (state, _, m, b) = wired()
        ask(state, m)
        b.t += 2
        for code: UInt16 in [0, 11, 48, 8, 2, 36] { _ = m.key(code: code) }  // "ab", Tab, "cd", Return
        #expect(b.answers == [false])
    }

    @Test func escapeAndClosingAreANo() {
        let (state, _, m, b) = wired()
        ask(state, m)
        _ = m.key(code: 53)
        ask(state, m, id: "2")
        m.close()
        #expect(b.answers == [false, false])
    }

    /// The button of an old card cannot answer the next question.
    @Test func aStaleCardAnswersNothing() {
        let (state, _, m, b) = wired()
        ask(state, m)
        state.overlay.model.answerConfirm(false)
        state.overlay.model.requestConfirm(id: "2", summary: "other", countdown: 40)
        b.t += 2
        m.answer(true)
        #expect(b.answers == [false])
    }

    @Test func aChangeAfterTheYesOffersANewReview() {
        let (state, s, m, _) = wired()
        s.events.task(TaskUpdated(taskID: "1", state: "active", title: "t"))
        s.events.reviewRefused("The recipient is now Ana, not who you approved. Nothing was done.", "press #4")
        s.events.error(ErrorEvent(code: "error", message: "x"))
        s.events.task(TaskUpdated(taskID: "1", state: "stopped", title: "t"))
        m.refresh()
        #expect(m.card == .changed("The recipient is now Ana, not who you approved. Nothing was done."))
        #expect(m.choices.map(\.title) == ["Review again", "Leave it"])
        m.press(1)
        #expect(m.card == nil && state.changedReview == nil)
    }

    @Test func aNoEndsTheJobAsStoppedNotFailed() {
        let (state, s, m, _) = wired()
        s.events.task(TaskUpdated(taskID: "1", state: "active", title: "t"))
        ask(state, m)
        m.press(0)
        s.events.error(ErrorEvent(code: "error", message: "x"))
        s.events.task(TaskUpdated(taskID: "1", state: "stopped", title: "t"))
        #expect(state.ending == .stopped && state.failure == nil)
        job(s, "2", code: "error")  // the next job's failure is its own
        #expect(state.failure == .failed)
    }

    /// Doing a job again that may have worked could send it twice.
    @Test func onlyAFailedJobInTheUsersOwnWordsIsOfferedAgain() {
        let (state, s, m, _) = wired()
        job(s, "1", code: "max_turns")
        m.refresh()
        #expect(!state.canRetry && !m.choices.contains { $0.title == "Try again" })
        job(s, "2", code: "unverified")
        m.refresh()
        #expect(m.choices.first?.title == "OK")
        job(s, "3", code: nil)  // ended on a question
        #expect(state.failure == nil)
    }

    @Test func aQuestionOffersItsAnswers() {
        let (state, _, m, _) = wired()
        state.companion.memoryEnabled = true
        state.showAnswer("Which seat?\n1. Window\n2. Aisle")
        m.refresh()
        #expect(m.card == .answer("Which seat?", choices: ["Window", "Aisle"]))
        state.companion.memoryEnabled = false  // then "Aisle" alone would mean nothing to the brain
        m.refresh()
        #expect(m.choices.map(\.title) == ["Reply"])
    }

    @Test func theCardStaysOnScreenAndOffItsSubject() {
        let screen = CGRect(x: 0, y: 0, width: 1440, height: 900), orb = CGRect(x: 700, y: 840, width: 60, height: 60)
        for near in [CGRect(x: 1300, y: 700, width: 80, height: 30), CGRect(x: 10, y: 10, width: 80, height: 30), CGRect(x: 600, y: 400, width: 80, height: 30)] {
            let f = CardController.frame(size: CGSize(width: 400, height: 300), near: near, orb: orb, mainHeight: 900, screens: [screen])
            #expect(screen.contains(f))
            #expect(!f.intersects(CGRect(x: near.minX, y: 900 - near.maxY, width: near.width, height: near.height)))
        }
        let under = CardController.frame(size: CGSize(width: 400, height: 300), near: nil, orb: orb, mainHeight: 900, screens: [screen])
        #expect(screen.contains(under) && abs(under.midX - orb.midX) < 1)
    }

    @Test func theCardLeavesTheKeyboardToSomeoneTyping() {
        #expect(!CardController.takesKeyboard(isReview: true, sinceLastKey: 0.3))
        #expect(CardController.takesKeyboard(isReview: true, sinceLastKey: 5))
        #expect(!CardController.takesKeyboard(isReview: false, sinceLastKey: 5))
    }
}
