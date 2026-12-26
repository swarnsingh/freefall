import AppKit
import FreefallClient
import FreefallCore
import SwiftUI

/// `FreefallApp --shot NAME`: render one window with sample data so the
/// design can be checked against the mock. No brain, no microphone, no prompts.
enum Shots {
    static var keep: [AnyObject] = []
    static let suite = "ai.freefall.app.shots"

    /// Sample settings go to a throwaway suite. They used to go to the user's
    /// own settings: a shot of the dry-run page left the real install on the
    /// Demo model, which plans and never acts.
    static func isolateSettings(store given: UserDefaults? = nil) {
        guard let store = given ?? UserDefaults(suiteName: suite) else { exit(2) }
        if given == nil { store.removePersistentDomain(forName: suite) }
        AppState.store = store
        HistoryStore.enabled = false
    }

    static func run(name: String, argv: [String]) {
        isolateSettings()
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        if let i = argv.firstIndex(of: "--theme"), i + 1 < argv.count {
            app.appearance = NSAppearance(named: argv[i + 1] == "dark" ? .darkAqua : .aqua)
        }
        let state = sample()
        let w: NSWindow
        switch name {
        case "popover", "popover-demo":
            if name == "popover-demo" {  // the Demo model with a Codex CLI signed in
                state.provider = "Demo"
                state.model = "demo"
                state.status = .off
                state.tasks = []
                state.chatgptSignIn = .chatgpt
                state.keyIsSaved = { _ in false }
            }
            let host = NSHostingView(rootView: PopoverView(state: state)
                .background(P.surface)
                .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.popover))
                .overlay(RoundedRectangle(cornerRadius: Theme.Radius.popover).stroke(P.hairline, lineWidth: 0.5)))
            let size = host.fittingSize
            w = NSWindow(contentRect: NSRect(origin: .zero, size: size), styleMask: [.borderless], backing: .buffered, defer: false)
            w.isOpaque = false
            w.backgroundColor = .clear
            w.contentView = host
        case _ where name == "onboarding" || name.hasPrefix("onboarding-"):
            // onboarding (agent), onboarding-share, -permissions, -voice, -practice (old names still work)
            let step = OnboardingRender.step(named: String(name.dropFirst("onboarding".count).drop { $0 == "-" }))
            w = AppWindows.make("onboarding", state: state)
            w.contentViewController = NSHostingController(rootView: OnboardingView(state: state, flow: .walked(to: step)))
            w.titlebarAppearsTransparent = true
            w.titleVisibility = .hidden
        case _ where name.hasPrefix("settings-"):  // settings-models, settings-privacy, ...
            if let i = argv.firstIndex(of: "--provider"), i + 1 < argv.count {
                state.provider = argv[i + 1]
                state.model = BrainLaunch.provider(named: argv[i + 1]).defaultModel
            }
            w = AppWindows.make("settings", state: state)
            let pane = SettingsView.Pane.allCases.first { $0.rawValue.lowercased() == name.dropFirst("settings-".count) }
            w.contentViewController = NSHostingController(rootView: SettingsView(state: state, pane: pane))
            w.setContentSize(NSSize(width: 700, height: 520))
        default:
            w = AppWindows.make(name, state: state)
        }
        if let i = argv.firstIndex(of: "--size"), i + 1 < argv.count {
            let n = argv[i + 1].split(separator: "x").compactMap { Double($0) }
            if n.count == 2 { w.setContentSize(NSSize(width: n[0], height: n[1])) }
        }
        w.level = .floating
        w.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        w.center()
        w.orderFrontRegardless()
        keep.append(w)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
            let mainH = CGDisplayBounds(CGMainDisplayID()).height
            let f = w.frame
            let s = String(format: "%.0f,%.0f,%.0f,%.0f", f.minX, mainH - f.maxY, f.width, f.height)
            // Window id for `screencapture -l` (captures only this window).
            if let i = argv.firstIndex(of: "--frame-file"), i + 1 < argv.count {
                try? String(w.windowNumber).write(toFile: argv[i + 1], atomically: true, encoding: .utf8)
            }
            print("window \(w.windowNumber) \(s)")
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) { exit(0) }
        app.run()
    }

    /// Sample tasks shaped like the design mock. Never saved to disk.
    static func sample() -> AppState {
        let s = AppState.shared
        s.keyIsSaved = { _ in true }  // the sample has a working model: no Keychain read, no offer
        s.chatgptSignIn = .missing  // and the Codex CLI is never run for a shot
        s.status = .connected
        s.label = .waiting
        s.mode = .background
        let now = Date()
        func step(_ id: String, _ line: String, _ text: String, _ st: Step.Status, _ c: [Double], waited: Double? = nil) -> Step {
            var x = Step(id: id, line: line, text: text, status: st)
            if c.count == 6 { (x.see, x.send, x.think, x.act, x.app, x.check) = (c[0], c[1], c[2], c[3], c[4], c[5]) }
            x.waitedMs = waited
            return x
        }
        var current = TaskRecord(id: "9", title: "Search for Jev", state: "active", started: now.addingTimeInterval(-6), mode: "background")
        current.steps = [
            step("c1", "say \"search for Jev\"", "Heard \"search for Jev\"", .done, [120, 60, 520, 40, 80, 80]),
            step("c2", "click 712 116", "Clicked the search field", .done, [90, 40, 610, 60, 210, 130]),
            step("c3", "type \"Jev\"", "Typed \"Jev\"", .done, [80, 40, 430, 90, 120, 80]),
            step("c4", "click 852 116", "Press Search", .waiting, []),
            step("c5", "done \"Check the results\"", "Check the results", .todo, []),
        ]
        var t1 = TaskRecord(id: "8", title: "Search for Jev", state: "done", started: now.addingTimeInterval(-600), ended: now.addingTimeInterval(-591.6), mode: "background",
                            notes: ["Typed Jev in Directory and pressed Search after the 3 s confirm. One result, Jev Lindqvist."])
        t1.steps = [
            step("a1", "click 712 116", "Clicked the search field", .done, [90, 40, 610, 120, 180, 100]),
            step("a2", "type \"Jev\"", "Typed into the field", .done, [80, 40, 430, 90, 120, 80]),
            step("a3", "click 852 116", "Pressed Search", .done, [90, 40, 410, 3260, 120, 100], waited: 3000),
            step("a4", "check \"Results for Jev\"", "Confirmed one result", .done, [60, 30, 300, 0, 0, 70]),
        ]
        let t2 = TaskRecord(id: "7", title: "Rename the Q4 deck in Finder", state: "done", started: now.addingTimeInterval(-7200), ended: now.addingTimeInterval(-7186), mode: "background")
        let t3 = TaskRecord(id: "6", title: "Find the Kitehouse invoice in Mail", state: "done", started: now.addingTimeInterval(-14400), ended: now.addingTimeInterval(-14378), mode: "dry-run")
        let t4 = TaskRecord(id: "5", title: "Book Thursday 3 pm with Sam", state: "stopped", started: now.addingTimeInterval(-90000), ended: now.addingTimeInterval(-89991), mode: "background")
        s.tasks = [current, t1, t2, t3, t4]
        return s
    }
}

/// `FreefallApp --render-pages DIR [WxH]`: every page to PNG in light and dark
/// with sample data. The windows are never put on the screen; no brain, no
/// microphone, no prompts, and the user's own settings are not touched.
@MainActor
enum PageRender {
    /// The orb in each of its states, on a light and a dark desktop.
    static func orb(_ state: AppState) -> some View {
        let labels: [(OrbLabel?, Bool)] = [
            (nil, false), (OrbLabel("Listening", .listening, canStop: true), false),
            (OrbLabel("Plan the Agra trip", .working, canStop: true), false),
            (OrbLabel("Waiting for your yes", .waiting, canStop: true), false),
            (OrbLabel("Done", .done, canStop: false), false), (OrbLabel("Stopped", .stopped, canStop: false), false),
            (OrbLabel("Could not finish", .problem, canStop: false), false), (nil, true),
            (OrbLabel("Find every invoice from last year and put them in one folder by month", .working, canStop: true), false),
        ]
        return LazyVGrid(columns: [GridItem(.fixed(560)), GridItem(.fixed(560))], spacing: 18) {
            ForEach(labels.indices, id: \.self) { i in
                OrbHUD(model: OrbModel(sample: labels[i].0, open: labels[i].1, state: state))
            }
        }
        .padding(24).background(P.surfaceSunken)
    }

    static func cards(_ state: AppState) -> some View {
        func row(_ k: ReviewDetails.Kind, _ n: String, _ v: String) -> ReviewDetails.Row { .init(kind: k, name: n, value: v) }
        let mail = ReviewCard(title: "Send this email?", rows: [
            row(.to, "To", "Sam Rao <sam@example.com>"), row(.subject, "Subject", "Trip to Agra"),
            row(.message, "Message", "Hi Sam, the train leaves at 8:10 on Saturday. I booked two seats and put the tickets in our folder."),
        ], approve: "Send to Sam Rao", never: "sends")
        let blind = ReviewCard(title: "Send this?", rows: [row(.message, "Message", "See you at eight")],
                               warning: "I can't read who this goes to. Check it in the window first.", approve: "Send", never: "sends")
        let all: [OrbCard] = [
            .review(id: "1", card: mail, ends: 40), .review(id: "2", card: blind, ends: 40),
            .changed("The recipient is now Ana Ruiz, not who you approved. Nothing was done."), .failed(.failed, why: nil), .failed(.unconfirmed, why: nil),
            .answer("The next train to Agra is at 8:10 from platform 4.", choices: []),
            .answer("Which seat do you want?", choices: ["Window", "Aisle", "Any seat"]),
        ]
        return LazyVGrid(columns: [GridItem(.fixed(430)), GridItem(.fixed(430))], spacing: 4) {
            ForEach(all.indices, id: \.self) { i in OrbCardView(model: CardModel(sample: all[i], state: state), now: 0) }
        }
        .padding(12).background(P.surfaceSunken)
    }

    static let names = ["orb", "cards", "popover", "history"] + SettingsView.Pane.allCases.map { "settings-\($0.rawValue.lowercased())" }

    static func page(_ name: String, _ state: AppState) -> AnyView {
        switch name {
        case "orb": return AnyView(orb(state))
        case "cards": return AnyView(cards(state))
        case "history": return AnyView(HistoryView(state: state))
        case "popover": return AnyView(PopoverView(state: state).background(P.surface))
        default:
            let pane = SettingsView.Pane.allCases.first { "settings-\($0.rawValue.lowercased())" == name } ?? .general
            return AnyView(SettingsView(state: state, pane: pane))
        }
    }

    static func run(to dir: String, size: NSSize?) -> Bool {
        KeychainStore.service = "ai.freefall.page-render"
        Shots.isolateSettings()
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        let state = Shots.sample()
        let out = URL(fileURLWithPath: dir)
        try? FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        var ok = true
        for name in names {
            for dark in [false, true] {
                app.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
                let host = NSHostingView(rootView: page(name, state))
                let s = ["popover", "orb", "cards"].contains(name) ? host.fittingSize : size ?? (name == "history" ? NSSize(width: 780, height: 520) : NSSize(width: 700, height: 520))
                let w = NSWindow(contentRect: NSRect(origin: .zero, size: s), styleMask: [.borderless], backing: .buffered, defer: false)
                w.isReleasedWhenClosed = false
                w.contentView = host
                w.setContentSize(s)
                RunLoop.main.run(until: Date().addingTimeInterval(0.35))  // lists fill on the next turns
                host.layoutSubtreeIfNeeded()
                let file = out.appendingPathComponent("\(name)-\(dark ? "dark" : "light").png")
                guard let rep = host.bitmapImageRepForCachingDisplay(in: host.bounds) else { ok = false; continue }
                host.cacheDisplay(in: host.bounds, to: rep)
                if (try? rep.representation(using: .png, properties: [:])?.write(to: file)) == nil { ok = false }
            }
        }
        return ok
    }
}

struct VisualEffect: NSViewRepresentable {
    let material: NSVisualEffectView.Material
    func makeNSView(context: Context) -> NSVisualEffectView {
        let v = NSVisualEffectView()
        v.material = material
        v.blendingMode = .behindWindow
        v.state = .active
        return v
    }
    func updateNSView(_ v: NSVisualEffectView, context: Context) {}
}
