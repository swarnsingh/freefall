import AppKit
import Foundation
import Testing
@testable import FreefallApp
import FreefallCore

@MainActor
struct DragDockTests {
    @Test func theReleaseThatEndsADragDoesNotOpenTheBar() {
        let name = "drag-dock-\(UUID().uuidString)"
        let d = UserDefaults(suiteName: name)!
        defer { d.removePersistentDomain(forName: name) }
        let model = OrbModel(sample: nil, open: false, state: AppState(store: d))
        var moves = 0, drops = 0
        model.onDrag = { moves += 1 }
        model.onDrop = { drops += 1 }
        model.drag()
        model.drop()
        model.tap()
        #expect(!model.barOpen && moves == 1 && drops == 1)
        model.tap(now: ProcessInfo.processInfo.systemUptime + 1)
        #expect(model.barOpen)
    }

    @Test func theDockIconIsOffUntilTurnedOnAndIsRemembered() {
        let name = "drag-dock-\(UUID().uuidString)"
        let d = UserDefaults(suiteName: name)!
        defer { d.removePersistentDomain(forName: name) }
        let state = AppState(store: d)
        var changes = 0
        state.dockChanged = { changes += 1 }
        #expect(!state.showInDock && AppDelegate.dockPolicy(show: state.showInDock) == .accessory)
        state.showInDock = true
        #expect(changes == 1 && d.bool(forKey: "showInDock"))
        #expect(AppDelegate.dockPolicy(show: state.showInDock) == .regular)
        #expect(AppState(store: d).showInDock)
    }

    @Test func aCardOpensAboveAnOrbAtTheBottom() {
        let screen = CGRect(x: 0, y: 0, width: 1440, height: 900)
        let size = CGSize(width: 384, height: 200)
        for place in OrbPlace.allCases {
            let orb = place.frame(size: CGSize(width: 84, height: 72), visible: screen)
            let card = CardController.frame(size: size, near: nil, orb: orb, mainHeight: 900, screens: [screen])
            #expect(screen.contains(card))
            #expect(place.isBottom ? card.midY > orb.midY : card.midY < orb.midY)
        }
    }
}
