import CoreGraphics
import Foundation
import Testing
@testable import FreefallClient
@testable import FreefallCore

/// The last check before an effect. Every executor here has a
/// RecordingPoster, so nothing can reach the system even when a test fails.
/// No session here is started and none runs a command outside dry-run.
@MainActor
struct ApprovalBindingTests {
    final class Box<T> { var value: T; init(_ v: T) { value = v } }

    /// Runs `after` once `limit` events went out: Stop in the middle.
    final class StoppingPoster: EventPoster {
        var log: [OSEvent] = []
        let limit: Int
        let after: () -> Void
        init(limit: Int, after: @escaping () -> Void) { (self.limit, self.after) = (limit, after) }
        func post(_ e: OSEvent, to target: PostTarget) throws {
            log.append(e)
            if log.count == limit { after() }
        }
    }

    func drive(_ poster: EventPoster) -> Executor { Executor(mode: .drive, poster: poster) }

    func waitUntil(_ cond: () -> Bool) async {
        let end = Date().addingTimeInterval(2)
        while !cond() && Date() < end { try? await Task.sleep(nanoseconds: 5_000_000) }
    }

    /// A session that asks about `press return`; the "window" is `screen`.
    func asked(_ screen: Box<String?>, mode: InputMode = .drive) -> (ClientSession, Box<[Envelope]>) {
        var cfg = SessionConfig()
        cfg.mode = mode
        cfg.captureEnabled = false
        cfg.autoConfirm = true  // no overlay: the policy says yes
        let s = ClientSession(config: cfg)
        let sent = Box<[Envelope]>([])
        s.connection.sentTap = { sent.value.append($0) }
        s.approvalReader = { _, _, _ in { _ in screen.value.map { ApprovalSeen(key: $0) } } }
        return (s, sent)
    }

    func request(_ id: String = "q1", line: String = "press return") -> ConfirmRequest {
        ConfirmRequest(confirmID: id, cmdID: "c1", summary: line, countdown: 60, action: .init(line: line, mode: "drive"))
    }

    func command(_ id: String? = "q1", line: String = "press return") -> WireCommand {
        var c = WireCommand(cmdID: "c1", line: line, mode: "drive")
        c.confirm_id = id
        return c
    }

    // MARK: the yes and the act

    /// The adversarial case: the user said yes, the brain's last check passed,
    /// the command is on its way, and the message changes before the key goes
    /// out. Nothing may be posted.
    @Test func aChangeAfterTheLastBrainCheckStopsTheSend() async throws {
        let screen = Box<String?>("to: ana, body: hello")
        let (s, sent) = asked(screen)
        s.confirm(request())
        await waitUntil { !sent.value.isEmpty }
        #expect(sent.value.last?.data["approved"]?.bool == true)

        let yes = try #require(s.takeApproval(command(), point: nil))
        let poster = RecordingPoster()
        let e = drive(poster)
        e.beforeEffect = { screen.value = "to: bob, body: hello" }  // after dispatch, right before the effect
        let out = e.guarded(s.effectCheck(ticket: s.generation, approved: yes)) { e.execute(.press(keys: ["return"]), mapping: nil) }
        #expect(!out.ok && out.error == "approval_changed" && out.effect == .cancelled)
        #expect(poster.log.isEmpty)
    }

    @Test func theSameScreenSendsOnce() async throws {
        let screen = Box<String?>("to: ana, body: hello")
        let (s, sent) = asked(screen)
        s.confirm(request())
        await waitUntil { !sent.value.isEmpty }
        let yes = try #require(s.takeApproval(command(), point: nil))
        #expect(s.takeApproval(command(), point: nil) == nil)  // used up

        let poster = RecordingPoster()
        let e = drive(poster)
        let out = e.guarded(s.effectCheck(ticket: s.generation, approved: yes)) { e.execute(.press(keys: ["return"]), mapping: nil) }
        #expect(out.ok && out.effect == .unknown)  // posted; the app confirms nothing
        #expect(poster.log.filter { $0.0.kind == .keyDown }.count == 1)
    }

    @Test func aScreenThatCannotBeReadAnyMoreIsAChange() async throws {
        let screen = Box<String?>("to: ana")
        let (s, sent) = asked(screen)
        s.confirm(request())
        await waitUntil { !sent.value.isEmpty }
        let yes = try #require(s.takeApproval(command(), point: nil))
        screen.value = nil
        let poster = RecordingPoster()
        let e = drive(poster)
        let out = e.guarded(s.effectCheck(ticket: s.generation, approved: yes)) { e.execute(.press(keys: ["return"]), mapping: nil) }
        #expect(out.error == "approval_changed" && poster.log.isEmpty)
    }

    @Test func aYesIsForOneExactCommand() async throws {
        let others: [(WireCommand, CGPoint?)] = [
            (command("q2"), nil), (command(nil), nil), (command(line: "press cmd+return"), nil),
            (command(), CGPoint(x: 1, y: 1)),
            ({ var c = command(); c.mode = "background"; return c }(), nil),
        ]
        for (other, point) in others {
            let (s, sent) = asked(Box("same"))
            s.confirm(request())
            await waitUntil { !sent.value.isEmpty }
            #expect(s.takeApproval(other, point: point) == nil, "\(other)")
            #expect(s.takeApproval(command(), point: nil) == nil)  // a wrong use spends it
        }
    }

    @Test func aStopDropsTheYes() async throws {
        let (s, sent) = asked(Box("same"))
        s.confirm(request())
        await waitUntil { !sent.value.isEmpty }
        s.halt(nack: .escape)
        #expect(s.takeApproval(command(), point: nil) == nil)
    }

    /// When the window cannot be read the user is not asked at all.
    @Test func anUnreadableWindowIsLeftToTheUser() async throws {
        let (s, sent) = asked(Box(nil))
        s.confirm(request())
        await waitUntil { !sent.value.isEmpty }
        let reply = try #require(sent.value.last)
        #expect(reply.data["approved"]?.bool == false && reply.data["reason"]?.string == "approval_unbound")
    }

    @Test func aDragOrAHeldKeyCannotBeTiedToAYes() {
        let e = drive(RecordingPoster())
        for c: Command in [.drag(x1: 1, y1: 1, x2: 9, y2: 9), .hold(key: "shift"), .holdMouse(button: .left)] {
            #expect(ApprovalBinding.reader(for: c, node: nil, point: CGPoint(x: 1, y: 1), executor: e) == nil)
        }
    }

    /// A real key goes to the app in front, whichever app was used last: the
    /// yes must be about that one. Background keys go to the app used last.
    @Test func aYesToAKeyIsAboutTheAppThatGetsIt() {
        let e = drive(RecordingPoster())
        e.lastPID = 4242
        e.frontmostPID = { 777 }
        #expect(e.keyRecipient() == 777)
        e.frontmostPID = { nil }
        #expect(e.keyRecipient() == nil)
        e.frontmostPID = { ProcessInfo.processInfo.processIdentifier }
        #expect(e.keyRecipient() == nil)
        let b = Executor(mode: .background, poster: RecordingPoster())
        b.lastPID = 4242
        b.frontmostPID = { 777 }
        #expect(b.keyRecipient() == 4242)
    }

    /// The first try may have worked: no second way after a yes.
    @Test func anApprovedStepIsTriedOnce() {
        let poster = RecordingPoster()
        let e = drive(poster)
        let out = e.guarded(EffectCheck(isCurrent: { true }, approval: { true })) {
            #expect(e.mayAct())  // an Accessibility press that reports failure
            return e.execute(.press(keys: ["return"]), mapping: nil)
        }
        #expect(!out.ok && out.effect == .unknown && poster.log.isEmpty)
    }

    // MARK: Stop

    @Test func aStopRightBeforeTheEffectPostsNothing() {
        let current = Box(true)
        let poster = RecordingPoster()
        let e = drive(poster)
        e.beforeEffect = { current.value = false }
        let out = e.guarded(EffectCheck(isCurrent: { current.value })) { e.execute(.press(keys: ["return"]), mapping: nil) }
        #expect(!out.ok && out.error == "stopped" && out.effect == .cancelled && poster.log.isEmpty)
    }

    /// Stop while the screen is being read again after a yes.
    @Test func aStopDuringTheRecheckPostsNothing() {
        let current = Box(true)
        let poster = RecordingPoster()
        let e = drive(poster)
        let out = e.guarded(EffectCheck(isCurrent: { current.value }, approval: { current.value = false; return true })) {
            e.execute(.press(keys: ["return"]), mapping: nil)
        }
        #expect(out.error == "stopped" && poster.log.isEmpty)
    }

    @Test func aStopInTheMiddleOfTypingIsUnknownNotUndone() {
        let current = Box(true)
        let poster = StoppingPoster(limit: 2) { current.value = false }
        let e = drive(poster)
        let text = String(repeating: "a long line of text ", count: 40)
        let out = e.guarded(EffectCheck(isCurrent: { current.value })) { e.execute(.type(text: text), mapping: nil) }
        #expect(!out.ok && out.error == "stopped" && out.effect == .unknown)
        #expect(poster.log.count == 2)
    }

    @Test func aStopSaysWhatTheCaughtCommandsDid() throws {
        var cfg = SessionConfig()
        cfg.mode = .dryRun
        let s = ClientSession(config: cfg)
        var sent: [Envelope] = []
        s.connection.sentTap = { sent.append($0) }
        s.inFlight = WireCommand(cmdID: "c1", line: "wait 5000", mode: "dry-run")
        s.queue = [WireCommand(cmdID: "c2", line: "press return", mode: "dry-run")]
        let effects = s.halt(nack: .escape)
        #expect(effects == [StoppedCommand(cmdID: "c1", effect: .cancelled), StoppedCommand(cmdID: "c2", effect: .cancelled)])
        let nack = try #require(sent.last { $0.type == EventType.inputNack })
        #expect(nack.data["effects"]?.array?.count == 2)
        #expect(s.queue.isEmpty && s.inFlight == nil)
    }

    @Test func thePillSaysWhenTheLastStepMayHaveRun() {
        #expect(ClientSession.stoppedText([]) == "Stopped")
        #expect(ClientSession.stoppedText([StoppedCommand(cmdID: "c", effect: .cancelled)]) == "Stopped")
        #expect(ClientSession.stoppedText([StoppedCommand(cmdID: "c", effect: .unknown)]) == "Stopped. Check the last step")
    }

    /// One app at a time, none picked yet: nothing about the app in front.
    @Test func withNoAppPickedTheBrainIsToldNothing() throws {
        var cfg = SessionConfig()
        cfg.captureMode = .app
        let s = ClientSession(config: cfg)
        var sent: [Envelope] = []
        s.connection.sentTap = { sent.append($0) }
        s.answerAX(AXQuery(query_id: "q", app: "Finder"))
        let reply = try #require(sent.last { $0.type == EventType.axResult })
        #expect(reply.data["elements"]?.array?.isEmpty == true && reply.data["app"]?.string == nil)
    }

    @Test func aLineSaidAfterAStopIsDropped() {
        let s = ClientSession(config: SessionConfig())
        var said: [String] = []
        s.events.say = { said.append($0) }
        s.say("before")
        s.userStop()
        s.say("late")
        #expect(said == ["before"])
    }
}
