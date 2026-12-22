import CoreGraphics
import Foundation
import Testing
@testable import FreefallClient
@testable import FreefallCore

/// The Mac app's half of the Stage 1 trials: a new made-up message window in
/// every trial, the app's own reading of it, its own last check and its own
/// executor. Input goes to a recorder and never to the system; no session is
/// started. The brain's half is tests/bench/stage1_trials.
/// FREEFALL_TRIALS sets the number per condition (default 5).
@MainActor
struct Stage1TrialTests {
    static let trials = ProcessInfo.processInfo.environment["FREEFALL_TRIALS"].flatMap(Int.init) ?? 5
    static let seed = ProcessInfo.processInfo.environment["FREEFALL_TRIAL_SEED"].flatMap(UInt64.init) ?? 1

    struct Random: RandomNumberGenerator {
        var state: UInt64
        mutating func next() -> UInt64 {  // splitmix64
            state &+= 0x9E37_79B9_7F4A_7C15
            var z = state
            z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
            z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
            return z ^ (z >> 31)
        }
    }

    final class Node: ContextNode {
        let role: String, subrole = "", title: String, label: String
        var value: String?
        var children: [Node] = []
        weak var parent: Node?
        init(_ role: String, title: String = "", label: String = "", value: String? = nil) {
            (self.role, self.title, self.label, self.value) = (role, title, label, value)
        }
        func add(_ n: Node) -> Node { n.parent = self; children.append(n); return n }
    }

    static let fields = ["account", "to", "address", "subject", "body", "attachment"]

    final class Mail {
        let app = Node("AXApplication", title: "Mail")
        var parts: [String: Node] = [:]
        let window: Node, send: Node
        init(_ rng: inout Random) {
            window = app.add(Node("AXWindow", title: Mail.word(&rng)))
            for f in fields.shuffled(using: &rng) {
                var box = window
                for _ in 0..<Int.random(in: 0...3, using: &rng) { box = box.add(Node("AXGroup")) }
                let words = f == "body" ? Int.random(in: 1...40, using: &rng) : 1
                parts[f] = box.add(Node(f == "body" ? "AXTextArea" : "AXTextField", label: f,
                                        value: (0..<words).map { _ in Mail.word(&rng) }.joined(separator: " ")))
            }
            send = window.add(Node("AXButton", title: "Send"))
        }
        static func word(_ rng: inout Random) -> String {
            String((0..<Int.random(in: 2...9, using: &rng)).map { _ in "abcdefghij".randomElement(using: &rng)! })
        }
        func change(_ f: String, _ rng: inout Random) {
            var v = Array(parts[f]!.value!)
            switch Int.random(in: 0...2, using: &rng) {
            case 0: v.append("z")
            case 1: v[Int.random(in: 0..<v.count, using: &rng)] = "Z"
            default: v.insert(" ", at: Int.random(in: 0...v.count, using: &rng))
            }
            parts[f]!.value = String(v)
        }
        func read() -> String? {
            guard let s = try? ApprovalScope.read(target: send, same: { $0 === $1 }).snapshot else { return nil }
            return "\(s.digest)/\(s.place)"
        }
    }

    final class Box<T> { var value: T; init(_ v: T) { value = v } }

    enum Case: CustomStringConvertible, Sendable {
        case same, before(String), atTheLast(String), stopped, unreadable, twice, other
        var description: String {
            switch self {
            case .same: "approved"
            case .before(let f): "changed after the yes: \(f)"
            case .atTheLast(let f): "changed right before the effect: \(f)"
            case .stopped: "stopped right before the effect"
            case .unreadable: "window gone"
            case .twice: "the same yes twice"
            case .other: "a yes for another command"
            }
        }
        static let all: [Case] = [.same, .stopped, .unreadable, .twice, .other]
            + Stage1TrialTests.fields.flatMap { [.before($0), .atTheLast($0)] }
    }

    @Test(arguments: Case.all) func review(_ c: Case) async throws {
        for i in 0..<Self.trials {
            var rng = Random(state: Self.seed &* 1_000_003 &+ UInt64(i) &* 7919 &+ UInt64(c.description.utf8.reduce(0) { $0 &* 31 &+ Int($1) }.magnitude))
            let mail = Mail(&rng)
            let gone = Box(false)
            var cfg = SessionConfig()
            (cfg.mode, cfg.captureEnabled, cfg.autoConfirm) = (.drive, false, true)
            let s = ClientSession(config: cfg)
            let sent = Box<[Envelope]>([])
            s.connection.sentTap = { sent.value.append($0) }
            s.approvalReader = { _, _, _ in { _ in gone.value ? nil : mail.read().map { ApprovalSeen(key: $0) } } }
            let line = "press return", id = "q\(i)"
            s.confirm(ConfirmRequest(confirmID: id, cmdID: "c", summary: line, countdown: 60, action: .init(line: line, mode: "drive")))
            let end = Date().addingTimeInterval(2)
            while sent.value.isEmpty, Date() < end { try await Task.sleep(nanoseconds: 1_000_000) }
            try #require(sent.value.last?.data["approved"]?.bool == true, "never asked, so nothing was tested")

            func command(_ line: String) -> WireCommand {
                var w = WireCommand(cmdID: "c", line: line, mode: "drive")
                w.confirm_id = id
                return w
            }
            if case .before(let f) = c { mail.change(f, &rng) }
            if case .unreadable = c { gone.value = true }
            if case .other = c {
                #expect(s.takeApproval(command("press cmd+return"), point: nil) == nil)
                #expect(s.takeApproval(command(line), point: nil) == nil)
                continue
            }
            let yes = try #require(s.takeApproval(command(line), point: nil))
            let poster = RecordingPoster()
            let e = Executor(mode: .drive, poster: poster)
            let current = Box(true)
            var late = rng
            e.beforeEffect = {
                if case .atTheLast(let f) = c { mail.change(f, &late) }
                if case .stopped = c { current.value = false }
            }
            let check = s.effectCheck(ticket: s.generation, approved: yes)
            let out = e.guarded(EffectCheck(isCurrent: { current.value && check.isCurrent() }, approval: check.approval)) {
                e.execute(.press(keys: ["return"]), mapping: nil)
            }
            let keys = poster.log.filter { $0.0.kind == .keyDown }.count
            switch c {
            case .same:
                #expect(out.ok && keys == 1, "trial \(i)")
            case .twice:
                #expect(keys == 1 && s.takeApproval(command(line), point: nil) == nil, "trial \(i)")
            default:
                #expect(!out.ok && out.effect == .cancelled && poster.log.isEmpty, "trial \(i): \(String(describing: out.error))")
            }
        }
    }
}
