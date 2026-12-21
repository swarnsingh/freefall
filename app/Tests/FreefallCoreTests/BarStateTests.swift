import Foundation
import Testing
@testable import FreefallCore

/// The new bar's state machine (docs/mockups/new-bar.html), apart from any view.
@Suite struct BarStateTests {
    let prompt = BarPrompt(id: "c1", text: "Delete “Report 12”?", taskID: "t1")

    func run(_ events: [BarEvent], from start: BarState = .resting) -> BarState {
        events.reduce(start) { BarState.reduce($0, $1) }
    }

    @Test func clickingThePillOpensTheBarAndTheMicOpensListening() {
        #expect(run([.clickPill]) == .composing)
        #expect(run([.micOrWake]) == .listening)
        #expect(run([.clickPill, .micOrWake]) == .listening)
    }

    @Test func submitStartsTheTaskFromTypingOrListening() {
        #expect(run([.clickPill, .submit(taskID: "t1")]) == .working(taskID: "t1"))
        #expect(run([.micOrWake, .submit(taskID: "t2")]) == .working(taskID: "t2"))
    }

    @Test func aQuestionWaitsForTheAnswerThenReturnsToTheSameTask() {
        let asking = run([.clickPill, .submit(taskID: "t1"), .ask(prompt)])
        #expect(asking == .awaitingAnswer(prompt))
        #expect(BarState.reduce(asking, .answer) == .working(taskID: "t1"))
    }

    @Test func aTaskEndsAsDoneOrAsAProblem() {
        let working = run([.clickPill, .submit(taskID: "t1")])
        let summary = BarSummary(text: "Note created", how: "skill", seconds: 6.2)
        #expect(BarState.reduce(working, .done(summary)) == .answered(summary))
        #expect(BarState.reduce(working, .failed("Notes did not open")) == .error("Notes did not open"))
        #expect(BarState.reduce(.awaitingAnswer(prompt), .failed("gone")) == .error("gone"))
    }

    @Test func stopAlwaysEndsWhatIsRunningAndNeverLeavesTheUserStuck() {
        #expect(BarState.reduce(.working(taskID: "t1"), .stop) == .answered(BarSummary(text: "Stopped", how: "stopped")))
        #expect(BarState.reduce(.awaitingAnswer(prompt), .stop) == .answered(BarSummary(text: "Stopped", how: "stopped")))
        for state in [BarState.composing, .listening, .resting, .error("x")] {
            #expect(BarState.reduce(state, .stop) == .resting)
        }
    }

    @Test func escapeClosesTheBarButNeverStopsATask() {
        #expect(run([.clickPill, .escape]) == .resting)
        #expect(run([.micOrWake, .escape]) == .resting)
        let working = BarState.working(taskID: "t1")
        #expect(BarState.reduce(working, .escape) == working)  // two Escapes arrive as .stop
    }

    @Test func aResultRestsAfterTheIdleTimeAndCanStartAgainAtOnce() {
        let done = BarState.answered(BarSummary(text: "ok"))
        #expect(BarState.reduce(done, .idle) == .resting)
        #expect(BarState.reduce(.error("x"), .idle) == .resting)
        #expect(BarState.reduce(done, .clickPill) == .composing)
        #expect(BarState.reduce(.error("x"), .micOrWake) == .listening)
        #expect(BarState.resultSeconds == 8)
    }

    @Test func eventsThatDoNotApplyChangeNothing() {
        #expect(BarState.reduce(.resting, .done(BarSummary(text: "x"))) == .resting)
        #expect(BarState.reduce(.resting, .answer) == .resting)
        #expect(BarState.reduce(.composing, .idle) == .composing)
        #expect(BarState.reduce(.working(taskID: "t"), .clickPill) == .working(taskID: "t"))
        #expect(BarState.reduce(.listening, .ask(prompt)) == .listening)
    }

    @Test func aPromptKeepsItsDefaults() {
        #expect(prompt.seconds == 45 && prompt.taskID == "t1")
    }
}

@Suite struct BarAnswerTests {
    @Test func wholeWordsAnswer() {
        for t in ["yes", "Yes.", " yeah ", "go ahead", "OK!"] { #expect(BarAnswer.read(t) == .yes) }
        for t in ["no", "No!", "cancel", "never mind", "stop"] { #expect(BarAnswer.read(t) == .no) }
    }

    @Test func anythingElseIsUnclearAndNeverApproves() {
        for t in ["", "yes but not the first one", "maybe", "yes no", "yesterday", "do not delete it"] {
            #expect(BarAnswer.read(t) == .unclear)
        }
    }
}

@Suite struct BarResultTextTests {
    @Test func theLastNoteOfThatTaskIsTheResult() {
        #expect(BarSummary.resultText(notes: ["Using skill new note", "Notes is open."]) == "Notes is open.")
        #expect(BarSummary.resultText(notes: ["first", "  second  "]) == "second")
    }

    @Test func aTaskWithoutAResultShowsNothingNeverItsTitle() {
        #expect(BarSummary.resultText(notes: []) == "")
        #expect(BarSummary.resultText(notes: ["Using skill new note", "  "]) == "")
    }
}
