import Foundation
import Testing
@testable import FreefallClient

@Suite struct ElectronAskTests {
    private let launch = Date(timeIntervalSince1970: 1_000)

    @Test func aFailedEnableIsRetriedUntilItWorks() {
        var st: ElementReader.AskState? = nil
        // First attempt fails (no permission yet): the next read asks again.
        var r = ElementReader.nextAsk(st, launch: launch)
        #expect(r.ask); st = r.state
        r = ElementReader.nextAsk(st, launch: launch)
        #expect(r.ask); st = r.state
        // Then it succeeds: no more asking.
        st?.enabled = true
        r = ElementReader.nextAsk(st, launch: launch)
        #expect(!r.ask)
    }

    @Test func anUnsupportedAppIsAskedOnlyAFewTimes() {
        var st: ElementReader.AskState? = nil
        var asks = 0
        for _ in 0..<10 {
            let r = ElementReader.nextAsk(st, launch: launch)
            if r.ask { asks += 1 }
            st = r.state
        }
        #expect(asks == ElementReader.maxEnableTries)
    }

    @Test func aReusedPidStartsOver() {
        var st = ElementReader.AskState(launch: launch, enabled: true, tries: 1)
        let r = ElementReader.nextAsk(st, launch: launch.addingTimeInterval(60))
        #expect(r.ask)
        st = r.state
        #expect(st.launch == launch.addingTimeInterval(60))
    }
}
