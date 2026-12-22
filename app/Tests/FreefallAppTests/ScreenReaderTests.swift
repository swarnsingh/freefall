import AppKit
import SwiftUI
import Testing
@testable import FreefallApp
@testable import FreefallClient
@testable import FreefallCore

/// What VoiceOver is given for every page, card and state of the orb: each
/// control has a name, and no two controls on a page share one. The windows
/// are never shown. It does not say how it sounds; that needs a person.
@MainActor
@Suite(.serialized) struct ScreenReaderTests {
    struct Control: CustomStringConvertible {
        let role: String, name: String
        var description: String { "\(role) \"\(name)\"" }
    }

    static let controls: Set<String> = ["AXButton", "AXTextField", "AXTextArea", "AXCheckBox", "AXSlider", "AXPopUpButton", "AXMenuButton", "AXRadioButton", "AXLink"]

    /// SwiftUI's nodes answer the accessibility methods without declaring the protocol.
    static func ask(_ o: NSObject, _ what: String) -> Any? {
        let s = Selector((what))
        return o.responds(to: s) ? o.perform(s)?.takeUnretainedValue() : nil
    }

    static func walk(_ e: Any, _ out: inout [Control], depth: Int = 0) {
        guard depth < 60, let o = e as? NSObject else { return }
        if let role = ask(o, "accessibilityRole") as? String, controls.contains(role) {
            let name = ["accessibilityLabel", "accessibilityTitle"].compactMap { ask(o, $0) as? String }.first { !$0.isEmpty } ?? ""
            out.append(Control(role: role, name: name))
        }
        for c in ask(o, "accessibilityChildren") as? [Any] ?? [] { walk(c, &out, depth: depth + 1) }
    }

    static func read(_ v: some View, _ size: CGSize = CGSize(width: 700, height: 3000)) -> [Control] {
        // SwiftUI builds the tree only once an assistive app has asked; this
        // says so to this process alone.
        NSApplication.shared.accessibilitySetValue(true, forAttribute: NSAccessibility.Attribute(rawValue: "AXEnhancedUserInterface"))
        let host = NSHostingView(rootView: AnyView(v))
        let w = NSWindow(contentRect: CGRect(origin: .zero, size: size), styleMask: [.borderless], backing: .buffered, defer: false)
        w.isReleasedWhenClosed = false
        w.contentView = host
        host.layoutSubtreeIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.15))
        var out: [Control] = []
        walk(host, &out)
        return out
    }

    static func problems(_ c: [Control]) -> [String] {
        let names = Dictionary(grouping: c.filter { !$0.name.isEmpty }, by: \.name)
        return c.filter { $0.name.isEmpty }.map { "no name: \($0.role)" }
            + names.filter { $0.value.count > 1 }.map { "\($0.value.count) controls called \"\($0.key)\"" }
    }

    func state() -> AppState {
        let s = OldAnswerTests().wired().0
        s.driveConsent = true
        s.voiceOn = true
        s.captureMode = .app
        return s
    }

    @Test(arguments: SettingsView.Pane.allCases) func settings(_ p: SettingsView.Pane) {
        let c = Self.read(SettingsView(state: state(), pane: p))
        #expect(c.count >= SettingsView.Pane.allCases.count, "nothing was read")
        #expect(Self.problems(c).isEmpty, "\(Self.problems(c).joined(separator: "\n"))")
    }

    @Test func history() {
        let s = state()
        for (i, t) in ["Search hotels", "Close the tab"].enumerated() {
            s.tasks.append(TaskRecord(id: "\(i)", title: t, state: "done", started: Date().addingTimeInterval(Double(-i)), mode: "dryRun"))
        }
        let c = Self.read(HistoryView(state: s, open: "0"))
        #expect(c.contains { $0.name.hasPrefix("Run again: Search hotels") })
        #expect(Self.problems(c).isEmpty, "\(Self.problems(c).joined(separator: "\n"))")
    }

    @Test func theOrbItsLabelAndTheBar() {
        for (label, open) in [(nil, false), (OrbLabel("Listening", .listening, canStop: true), false), (OrbLabel("Job", .working, canStop: true), true)] as [(OrbLabel?, Bool)] {
            let c = Self.read(OrbHUD(model: OrbModel(sample: label, open: open, state: state())))
            #expect(c.contains { $0.name == "Freefall" })
            #expect((label?.canStop ?? false) == c.contains { $0.name == "Stop" })
            #expect(Self.problems(c).isEmpty, "\(Self.problems(c).joined(separator: "\n"))")
        }
    }

    @Test func everyCard() {
        let mail = ReviewCard(title: "Send this email?", rows: [.init(kind: .to, name: "To", value: "Sam")], approve: "Send to Sam", never: "sends")
        let cards: [(OrbCard, [String])] = [
            (.review(id: "1", card: mail, ends: 0), ["Cancel", "Send to Sam"]), (.changed("x"), ["Close", "Review again", "Leave it"]),
            (.failed(.unconfirmed, why: nil), ["Close", "OK", "Tell it what to do"]), (.answer("Which?", choices: ["A", "B"]), ["Close", "A", "B"]),
        ]
        for (card, want) in cards {
            let c = Self.read(OrbCardView(model: CardModel(sample: card, state: state())), CGSize(width: 440, height: 500))
            #expect(Set(c.map(\.name)) == Set(want), "\(c)")
            #expect(Self.problems(c).isEmpty, "\(Self.problems(c).joined(separator: "\n"))")
        }
    }

    /// The check itself notices.
    @Test func aNamelessOrDoubledControlIsFound() {
        let v = VStack { Button("Change") {}; Button("Change") {}; Button {} label: { Circle().frame(width: 9, height: 9) } }
        #expect(Self.problems(Self.read(v)).count == 2, "\(Self.read(v))")
    }
}

/// The consent window cannot be resized: it once cut off "I understand" when
/// the text above grew.
@MainActor @Test func theWholeConsentPageShows() {
    for mode in [CaptureMode.screen, .app] {
        let s = OldAnswerTests().wired().0
        s.provider = "Claude plan with Terra fallback"
        s.consent = Disclosure.Consent.load(stored: ["Anthropic (OpenAI on Claude plan limit)"], legacyAccepted: false, legacyRecipients: { [] })
        s.captureMode = mode
        #expect(s.disclosureNewLine != nil)
        let w = AppWindows.make("disclosure", state: s)
        w.isReleasedWhenClosed = false
        w.layoutIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.15))
        let need = NSHostingView(rootView: DisclosureView(state: s)).fittingSize
        #expect(need.height > 230)
        #expect(w.contentView!.frame.height >= need.height - 1, "\(mode): shows \(w.contentView!.frame.height) of \(need.height)")
        let names = ScreenReaderTests.read(DisclosureView(state: s), need).map(\.name)
        #expect(names.contains("I understand"))
    }
}
