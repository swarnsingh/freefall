import Testing
@testable import FreefallCore

@Suite struct SameDialogTests {
    @Test func aPanelThatLoadsMoreLabelsIsStillTheSameDialog() {
        let listed = "save Do you want to keep this new document “Untitled 3”? You can choose to save your changes."
        let now = "save Where: Do you want to keep this new document “Untitled 3”? You can choose to save your changes. Save As: Tags:"
        #expect(ElementContext.sameDialog(listed, now))
    }

    @Test func aDifferentQuestionIsADifferentDialog() {
        #expect(!ElementContext.sameDialog("Delete “Report 12”? This cannot be undone.",
                                           "Delete “Payroll”? This cannot be undone."))
        #expect(!ElementContext.sameDialog("Keep “Untitled 3”?", "Keep “Untitled 4”?"))
    }

    @Test func withoutAQuestionTheTextMustMatch() {
        #expect(ElementContext.sameDialog("Export finished.", "Export finished."))
        #expect(!ElementContext.sameDialog("Export finished.", "Export failed."))
        #expect(!ElementContext.sameDialog("", "Delete everything? This cannot be undone."))
    }

    @Test func aChangedStatementIsADifferentDialog() {
        // PR #1: the same question after a different object is not the same dialog.
        #expect(!ElementContext.sameDialog("Report A will be deleted. Are you sure?",
                                           "Report B will be deleted. Are you sure?"))
        #expect(ElementContext.sameDialog("Report A will be deleted. Are you sure?",
                                          "Where: Report A will be deleted. Are you sure? Tags:"))
    }
}
