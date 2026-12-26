import AppKit
import Testing
@testable import FreefallClient
@testable import FreefallCore

/// A click on a window that is behind: it is brought forward first, or
/// nothing is clicked. Made-up window lists and a RecordingPoster only.
@Suite struct ClickPointTests {
    static func win(_ pid: Int32, layer: Int = 0, n: Int = 1, _ r: CGRect = CGRect(x: 0, y: 0, width: 500, height: 500)) -> [String: Any] {
        [kCGWindowOwnerPID as String: NSNumber(value: pid), kCGWindowLayer as String: NSNumber(value: layer), kCGWindowNumber as String: NSNumber(value: n),
         kCGWindowBounds as String: ["X": r.minX, "Y": r.minY, "Width": r.width, "Height": r.height]]
    }
    let p = CGPoint(x: 50, y: 50), own: pid_t = 9

    func behind(_ w: [[String: Any]], front: pid_t?, through: Set<Int> = []) -> pid_t? {
        Apps.behind(w, at: p, front: front, own: own, clickThrough: through)
    }

    @Test func aWindowBehindIsRaisedFirst() {
        #expect(behind([Self.win(2)], front: 3) == 2)
        #expect(behind([Self.win(2)], front: 2) == nil)
        #expect(behind([Self.win(9), Self.win(2)], front: 2) == 2, "Freefall's own window covers it")
        #expect(behind([Self.win(9, n: 7), Self.win(2)], front: 2, through: [7]) == nil, "clicks pass through the overlay")
    }

    @Test func menusAndPanelsAreLeftAlone() {
        #expect(behind([Self.win(3, layer: 101), Self.win(2)], front: 3) == nil)
        #expect(behind([], front: 3) == nil)
    }

    @Test func theAppUnderFreefallsWindowIsTheOneRead() {
        #expect(Apps.topWindowPID([Self.win(9), Self.win(4, layer: 25), Self.win(2), Self.win(3)], excluding: 9) == 2)
        #expect(Apps.topWindowPID([Self.win(9)], excluding: 9) == nil)
    }

    @Test func theClickGoesOutOnlyOnceTheWindowIsInFront() {
        for works in [true, false] {
            let poster = RecordingPoster(), e = Executor(mode: .drive, poster: poster)
            var front: pid_t = 3, raised = 0
            e.frontmostPID = { front }
            e.behindClick = { _ in front == 2 ? nil : 2 }
            e.raise = { pid, _ in raised += 1; if works { front = pid } }
            let display = DisplayGeometry(id: 1, x: 0, y: 0, widthPt: 1280, heightPt: 800, scale: 1)
            let out = e.execute(.click(x: 50, y: 50, button: .left, count: 1), mapping: Displays.mapping(for: display))
            #expect(raised == 1 && out.ok == works)
            #expect(poster.log.contains { $0.0.kind == .mouseDown } == works)
        }
    }

    /// Real Safari, 23 Dec: with the pointer already at the spot, its own
    /// window hid the one behind, nothing was raised and 4 of 5 clicks were lost.
    @Test func thePointerItselfIsNotAWindowOnTop() {
        let pointer = Self.win(1, layer: Int(CGWindowLevelForKey(.cursorWindow)), CGRect(x: 45, y: 45, width: 28, height: 40))
        #expect(behind([pointer, Self.win(2)], front: own) == 2)
        #expect(behind([pointer, Self.win(3, layer: 101), Self.win(2)], front: 3) == nil, "a menu still counts")
        let stack = Executor.clickStack([pointer, Self.win(2)], target: 2, own: own, ownClickThrough: [], ownTakingClicks: [])
        #expect(stack.count == 1 && stack[0].isTarget, "nor does it block a click in Private mode")
    }

    @Test func aFloatingPanelTakesTheClickNotTheWindowUnderIt() {
        func owner(_ w: [[String: Any]], front: pid_t? = 2) -> [Int32]? {
            Apps.clickOwner(w, at: p, front: front, own: own).map { [$0.pid, $0.panel ? 1 : 0] }
        }
        let pointer = Self.win(1, layer: Int(CGWindowLevelForKey(.cursorWindow)))
        #expect(owner([pointer, Self.win(5, layer: 3), Self.win(2)]) == [5, 1])
        #expect(owner([pointer, Self.win(9), Self.win(2)]) == [2, 0], "Freefall's own window is moved out of the way")
        #expect(owner([Self.win(1, layer: Int(CGWindowLevelForKey(.mainMenuWindow))), Self.win(3)]) == [2, 1], "the menu bar is the front app's")
        #expect(owner([]) == nil)
    }

    /// Real, 23 Dec: an approved Cmd+Q for Calculator quit Freefall, whose card still had the keyboard.
    @Test func noKeyGoesOutWhileFreefallHasTheKeyboard() {
        let display = DisplayGeometry(id: 1, x: 0, y: 0, widthPt: 1280, heightPt: 800, scale: 1)
        for cmd in [Command.press(keys: ["cmd", "q"]), .type(text: "hi")] {
            for gives in [true, false] {
                let poster = RecordingPoster(), e = Executor(mode: .drive, poster: poster)
                var postedBefore: Int?
                e.yieldKeyboard = { postedBefore = poster.log.count; return gives }
                let out = e.execute(cmd, mapping: Displays.mapping(for: display))
                #expect(out.ok == gives && postedBefore == 0 && poster.log.isEmpty == !gives)
            }
            let poster = RecordingPoster(), e = Executor(mode: .drive, poster: poster)
            e.ownKeyboard = { true }  // a card opened just after
            #expect(!e.execute(cmd, mapping: Displays.mapping(for: display)).ok)
            #expect(!poster.log.contains { $0.0.kind == .keyDown || $0.0.kind == .unicode })
        }
        let poster = RecordingPoster(), e = Executor(mode: .drive, poster: poster)
        var asked = false
        e.yieldKeyboard = { asked = true; return false }
        #expect(e.execute(.click(x: 50, y: 50, button: .left, count: 1), mapping: Displays.mapping(for: display)).ok && !asked)
    }

    @MainActor @Test func freefallNeverObeysItsOwnShortcut() {
        func key(_ flags: CGEventFlags, ours: Bool) -> CGEvent? {
            let e = CGEvent(keyboardEventSource: nil, virtualKey: 12, keyDown: true)
            e?.flags = flags
            if ours { e?.setIntegerValueField(.eventSourceUserData, value: Freefall.eventTag) }
            return e
        }
        let panel = OrbPanel()
        #expect(OwnWindows.ignores(key(.maskCommand, ours: true), key: panel) && OwnWindows.ignores(key(.maskCommand, ours: true), key: nil))
        #expect(!OwnWindows.ignores(key(.maskCommand, ours: false), key: panel), "the user's own Cmd+Q still works")
        #expect(!OwnWindows.ignores(key([], ours: true), key: panel))
        #expect(!OwnWindows.ignores(key(.maskCommand, ours: true), key: NSWindow()))
    }

    @Test func aPageFromAnotherAppNamesItsBrowser() {
        #expect(PageReader.otherApp("Safari", pid: 5, worked: 6) == "Safari")
        #expect(PageReader.otherApp("Safari", pid: 5, worked: 5) == nil)
        #expect(PageReader.otherApp("Safari", pid: 5, worked: nil) == nil)
    }
}
