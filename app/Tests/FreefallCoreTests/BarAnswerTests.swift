import Testing
@testable import FreefallCore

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
