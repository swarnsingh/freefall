import Foundation
import FreefallCore
import Testing
@testable import FreefallApp

@Test func historySearchIgnoresLeadingAndTrailingWhitespace() {
    let date = Date(timeIntervalSince1970: 0)
    let unrelated = TaskRecord(id: "1", title: "Shopping", state: "done", started: date, mode: "dryRun")
    let matching = TaskRecord(id: "2", title: "Draft notes", state: "done", started: date, mode: "dryRun")
    let tasks = [unrelated, matching]

    #expect(HistoryView.filter(tasks, matching: "  draft notes\n") == [matching])
    #expect(HistoryView.filter(tasks, matching: "\t \n") == tasks)
    #expect(HistoryView.filter(tasks, matching: "draft  notes").isEmpty)
}

@Test func historySaysHowAJobEnded() {
    var t = TaskRecord(id: "1", title: "Close the tab", state: "stopped", started: Date(), mode: "dryRun")
    #expect(HistoryView.result(t) == "Stopped before it was done")
    t.state = "done"
    #expect(HistoryView.result(t) == "Done")
    t.notes = ["64"]
    #expect(HistoryView.result(t) == "64")
}

@MainActor @Test func settingsSidebarStopsAtItsEnds() {
    #expect(SettingsView.Pane.general.moved(-1) == .general && SettingsView.Pane.about.moved(1) == .about)
    #expect(SettingsView.Pane.general.moved(1) == .voice)
}

/// Tests run beside the user's own files and must never open them.
@MainActor @Test func testsNeverTouchTheUsersHistoryOrMemory() {
    #expect(!HistoryStore.enabled && HistoryStore.load().isEmpty)
    #expect(AppState.memoryDirectory != MemoryStore.defaultDirectory)
}
