import CoreGraphics
import Testing
@testable import FreefallCore

@Suite struct OrbLabelTests {
    func facts(_ set: (inout OrbLabel.Facts) -> Void) -> OrbLabel.Facts {
        var f = OrbLabel.Facts()
        f.connected = true
        set(&f)
        return f
    }

    @Test func theLabelNamesTheJob() {
        #expect(OrbLabel.now(facts { $0.job = " Plan the Agra trip " }) == OrbLabel("Plan the Agra trip", .working, canStop: true))
        #expect(OrbLabel.now(facts { $0.job = "  " })?.text == "Working")
        #expect(OrbLabel.now(facts { _ in }) == nil)
    }

    @Test func aQuestionComesBeforeTheJob() {
        #expect(OrbLabel.now(facts { $0.job = "Send it"; $0.waitingForYes = true })?.text == "Waiting for your yes")
    }

    /// Whatever runs can be stopped from the label: every mix of what can be going on.
    @Test func whateverRunsHasAStop() {
        for bits in 0..<64 {
            let f = facts {
                $0.waitingForYes = bits & 1 != 0
                $0.listening = bits & 2 != 0
                $0.job = bits & 4 != 0 ? "Job" : nil
                $0.thinking = bits & 8 != 0
                $0.live = bits & 16 != 0
                $0.queued = bits & 32 != 0
            }
            #expect(OrbLabel.now(f)?.canStop ?? false == (bits != 0), "\(bits)")
        }
        // Live keeps its Stop also under an ending or a notice.
        #expect(OrbLabel.now(facts { $0.live = true; $0.ending = .done })?.canStop == true)
        #expect(OrbLabel.now(facts { $0.live = true; $0.notice = "x" })?.canStop == true)
    }

    @Test func onlyADoneJobIsCalledDone() {
        typealias E = OrbLabel.Ending
        #expect(E.of(state: "done", stoppedByUser: false, problem: nil) == .done)
        #expect(E.of(state: "stopped", stoppedByUser: true, problem: "error") == .stopped)
        #expect(E.of(state: "stopped", stoppedByUser: false, problem: "unverified") == .unconfirmed)
        #expect(E.of(state: "stopped", stoppedByUser: false, problem: "max_turns") == .failed)
        #expect(E.of(state: "stopped", stoppedByUser: false, problem: nil) == .asked)
        #expect(E.of(state: "active", stoppedByUser: true, problem: "x") == nil)
        for e in [E.stopped, .unconfirmed, .failed, .asked] {
            #expect(OrbLabel.now(facts { $0.ending = e })?.text != "Done")
        }
        #expect(OrbLabel.now(facts { $0.ending = .unconfirmed })?.text == "Could not confirm it")
    }

    /// A job left over when the connection dropped is not shown as running.
    @Test func aLostConnectionShowsWhatWentWrongNotTheJob() {
        let f = facts { $0.connected = false; $0.job = "Job"; $0.notice = "Lost the brain" }
        #expect(OrbLabel.now(f) == OrbLabel("Lost the brain", .problem, canStop: false))
    }

    @Test func theOrbStaysOnTheScreenAndGrowsTowardTheMiddle() {
        let v = CGRect(x: -1440, y: 100, width: 1440, height: 800)
        for place in OrbPlace.allCases {
            let small = place.frame(size: CGSize(width: 84, height: 72), visible: v), big = place.frame(size: CGSize(width: 548, height: 140), visible: v)
            #expect(v.contains(small) && v.contains(big))
            #expect(place.isBottom ? small.minY == big.minY : small.maxY == big.maxY)
            #expect(v.contains(place.frame(size: CGSize(width: 9000, height: 9000), visible: v)))
        }
        #expect(OrbPlace.center.frame(size: CGSize(width: 100, height: 50), visible: v).midX == v.midX)
    }

    @Test func aDraggedOrbSnapsToTheNearestPlace() {
        let v = CGRect(x: -1440, y: 100, width: 1440, height: 800)
        func at(_ x: CGFloat, _ y: CGFloat) -> OrbPlace { OrbPlace.nearest(to: CGPoint(x: x, y: y), visible: v) }
        #expect(at(-1400, 880) == .left && at(-720, 880) == .center && at(-20, 880) == .right)
        #expect(at(-1400, 120) == .bottomLeft && at(-720, 120) == .bottomCenter && at(-20, 120) == .bottomRight)
        #expect(at(-1081, 501) == .left && at(-1079, 501) == .center && at(-361, 499) == .bottomCenter && at(-359, 499) == .bottomRight)
        #expect(at(-9000, -9000) == .bottomLeft && at(9000, 9000) == .right)  // let go off the screen
        // The places saved before dragging existed still read.
        #expect(["left", "center", "right"].map { OrbPlace(rawValue: $0) } == [.left, .center, .right])
    }
}
