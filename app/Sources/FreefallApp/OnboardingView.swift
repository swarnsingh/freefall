import AppKit
import FreefallClient
import FreefallCore
import SwiftUI

/// First run: three steps (Agent, Permissions, Voice), then an optional
/// practice run. FreefallCore `OnboardingFlow` holds the order and the gates.
/// 720 x 700, hidden title bar. The agent page and the voice page live in
/// OnboardingAgentStep.swift and OnboardingVoiceStep.swift.
///
/// Gates kept from before: nothing is captured or sent before the disclosure
/// is accepted for everyone who would receive data (`AppState.connect()`
/// still refuses on its own), Skip never passes the disclosure or the
/// permissions page, and the only thing that can send (a dry run on your own
/// screen) needs the consent at that moment. A first run that is closed or
/// relaunched resumes on the page it left (`OnboardingFlow.resume`).
struct OnboardingView: View {
    @ObservedObject var state: AppState
    @StateObject var perms = PermissionsModel()
    @StateObject var mic = MicrophonePermission()
    @StateObject var speech: SpeechModels
    @ViewState var flow: OnboardingFlow
    @ViewState var keyDraft = KeychainDraft()
    @ViewState var keyCheck: KeyCheckPhase = .idle
    @ViewState var manualOpen: Bool?
    @ViewState var apps: [String] = []
    @ViewState var guide: GuidePhase
    @ViewState var guideTask: Task<Void, Never>?
    @ViewState var launchAtLogin = false
    @ViewState var launchNote: String?
    @Environment(\.accessibilityReduceMotion) var reduceMotion
    @Environment(\.colorScheme) var scheme
    @Environment(\.onboardingStatic) var isStatic
    /// Screenshots only: Accessibility, Screen Recording, Microphone as shown.
    var previewGrants: [Bool]?
    var finish: () -> Void

    static let size = CGSize(width: 720, height: 700)
    /// The practice stage's height (PracticeStage coordinates).
    static let practiceHeight: CGFloat = 168

    init(state: AppState, flow: OnboardingFlow = OnboardingFlow(), guide: GuidePhase = .idle,
         previewGrants: [Bool]? = nil, speechPreview: SpeechInstall? = nil, keyCheck: KeyCheckPhase = .idle,
         manualOpen: Bool? = nil, finish: @escaping () -> Void = {}) {
        self.state = state
        _flow = State(initialValue: flow)
        _guide = State(initialValue: guide)
        _speech = StateObject(wrappedValue: SpeechModels(preview: speechPreview))
        _keyCheck = State(initialValue: keyCheck)
        _manualOpen = State(initialValue: manualOpen)
        self.previewGrants = previewGrants
        self.finish = finish
    }

    var facts: OnboardingFlow.Facts {
        OnboardingFlow.Facts(consentCovered: state.disclosureAccepted, permissionsGranted: grantedCount == 3)
    }

    var body: some View {
        ZStack {
            P.surface
            stepPage
                .id(flow.step)
                .transition(pageTransition)
        }
        .frame(minWidth: Self.size.width, idealWidth: Self.size.width, maxWidth: .infinity,
               minHeight: Self.size.height, idealHeight: Self.size.height, maxHeight: .infinity)
        .ignoresSafeArea()
        .onAppear {
            perms.poll()
            mic.refresh()
            apps = SettingsView.appChoices(state.privateApp)
            launchAtLogin = state.loginItem.isOn
            launchNote = state.loginItem.note
            if !isStatic { remember(flow.step) }
        }
        .onDisappear {
            perms.stopPolling()
            guideTask?.cancel()
            state.testVoice?.stop()
        }
        .onChange(of: flow.step) { _, step in if !isStatic { remember(step) } }
        // Back from System Settings: pick up a switch turned on there.
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            mic.refresh()
            perms.refresh()
        }
    }

    /// A first run resumes here after a relaunch (Run onboarding again starts over).
    func remember(_ step: OnboardingStep) {
        if !state.onboarded { state.onboardingResumeStep = step.key }
    }

    var pageTransition: AnyTransition {
        reduceMotion ? .opacity
            : .asymmetric(insertion: .move(edge: .trailing).combined(with: .opacity),
                          removal: .move(edge: .leading).combined(with: .opacity))
    }

    var pageAnimation: Animation {
        reduceMotion ? .easeOut(duration: 0.15) : .spring(response: 0.5, dampingFraction: 0.88)
    }

    // MARK: - Moves

    func move(_ change: (inout OnboardingFlow) -> Bool) {
        var f = flow
        guard change(&f) else { return }
        if f.finished { complete(); return }
        withAnimation(pageAnimation) { flow = f }
    }

    func primary() {
        if flow.step == .share { state.acceptDisclosure() }
        move { $0.next(facts) }
    }

    func complete() {
        guideTask?.cancel()
        state.testVoice?.stop()
        state.onboarded = true
        state.onboardingResumeStep = nil
        finish()
    }

    var primaryTitle: String {
        switch flow.step {
        case .share: return "I understand"
        case .practice: return "Done"
        default: return "Continue"
        }
    }

    var primaryEnabled: Bool {
        switch flow.step {
        case .share: return !(state.captureMode == .app && state.sharedApp == nil)
        case .practice: return flow.canFinish(facts)
        default: return true
        }
    }

    var primaryHint: String {
        switch flow.step {
        case .share: return "Agrees to what is sent and to whom, then goes on. Nothing is sent before this."
        case .practice: return "Finishes setup. You can change all of this in Settings."
        case .permissions: return "Goes to Voice"
        default:
            var f = flow
            return f.next(facts) ? "Goes to \(f.step.name)" : "Goes to the next step"
        }
    }

    // MARK: - Layout

    /// The sky band with art; the agent and voice pages carry the most and have none.
    var heroHeight: CGFloat {
        switch flow.step {
        case .agent, .voice: return 0
        case .share: return 160
        case .permissions: return 132
        case .practice: return Self.practiceHeight
        }
    }

    var stepPage: some View {
        VStack(spacing: 0) {
            topBar.padding(.horizontal, 28).padding(.top, 22).padding(.bottom, 12)
            if heroHeight > 0 {
                hero.frame(height: heroHeight).frame(maxWidth: .infinity).clipped().accessibilityHidden(true)
            }
            scrolling {
                VStack(alignment: .leading, spacing: 0) {
                    header
                    stepBody.padding(.top, 14)
                }
                .padding(.horizontal, 40)
                .padding(.top, 14)
                .padding(.bottom, 12)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            Rectangle().fill(P.hairlineStrong).frame(height: 1).accessibilityHidden(true)
            footer.padding(.horizontal, 40).padding(.vertical, 14)
        }
    }

    /// A ScrollView in the app (large text never clips); plain in the PNG
    /// renderer, which cannot draw AppKit-backed views.
    @ViewBuilder func scrolling<C: View>(@ViewBuilder _ content: () -> C) -> some View {
        if isStatic {
            content().frame(minHeight: 0, maxHeight: .infinity, alignment: .top).clipped()
        } else {
            ScrollView { content() }.frame(maxHeight: .infinity)
        }
    }

    /// "Freefall" and the three steps, as pills. The step in progress is
    /// raised and bold; finished ones carry a check (never colour alone).
    var topBar: some View {
        HStack(spacing: 12) {
            Text("Freefall").font(T.title).foregroundStyle(P.ink)
                .accessibilityHidden(true)
            Spacer()
            HStack(spacing: 2) {
                ForEach(OnboardingTab.allCases, id: \.self) { tab in tabPill(tab) }
            }
            .padding(3)
            .background(RoundedRectangle(cornerRadius: Theme.Radius.button).fill(P.surfaceSunken))
            .overlay(RoundedRectangle(cornerRadius: Theme.Radius.button).stroke(P.hairline, lineWidth: 1))
            .accessibilityElement(children: .ignore)
            .voiceLabel(progressLabel)
        }
    }

    func tabPill(_ tab: OnboardingTab) -> some View {
        let current = flow.step.tab == tab
        let done = flow.step.tab.map { tab.rawValue < $0.rawValue } ?? true
        return HStack(spacing: 5) {
            if done && !current {
                Image(systemName: "checkmark").font(T.icon(10, .bold))
            } else {
                Text("\(tab.number)").font(T.label).monospacedDigit()
            }
            Text(tab.name).font(current ? T.label : T.callout)
        }
        .foregroundStyle(current ? P.ink : P.ink2)
        .padding(.horizontal, 12).frame(minHeight: 28)
        .background {
            if current {
                RoundedRectangle(cornerRadius: Theme.Radius.segment).fill(P.raised).shadow(color: P.shadow.opacity(0.12), radius: 1.5, y: 1)
            }
        }
    }

    var progressLabel: String {
        guard let tab = flow.step.tab else { return "All three steps done. Practice, optional." }
        return "Step \(tab.number) of \(OnboardingFlow.tabCount): \(tab.name)"
            + (flow.step == .share ? ", what is sent" : "")
    }

    var header: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(copy.title)
                .font(T.display).tracking(-0.4)
                .foregroundStyle(P.ink)
                .fixedSize(horizontal: false, vertical: true)
                .voiceLabel(copy.title)
                .accessibilityAddTraits(.isHeader)
            Text(copy.subtitle)
                .font(T.body)
                .foregroundStyle(P.ink2)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    var footer: some View {
        HStack(spacing: 14) {
            if flow.canGoBack {
                Button { move { $0.back() } } label: {
                    Label("Back", systemImage: "chevron.left").labelStyle(.titleAndIcon)
                }
                .buttonStyle(LinkButton(color: P.ink2))
                .keyboardShortcut(.cancelAction)
                .voiceControl("Back", hint: "Goes to the previous step. Esc also goes back.")
            }
            Spacer()
            if let note = footerNote {
                Text(note).font(T.label).foregroundStyle(P.ink2)
            }
            if flow.canSkip {
                Button("Skip") { move { $0.skip(facts) } }
                    .buttonStyle(LinkButton(color: P.ink2))
                    .voiceControl("Skip", hint: skipHint)
            }
            Button(primaryTitle) { primary() }
                .buttonStyle(PrimaryButton())
                .keyboardShortcut(.defaultAction)
                .disabled(!primaryEnabled)
                .voiceControl(primaryTitle, hint: primaryHint + ". Return also does this.")
        }
    }

    var skipHint: String {
        if let target = flow.skipTarget(facts) { return "Keeps the defaults and goes to \(target.name)" }
        return "Keeps the defaults and finishes setup"
    }

    var footerNote: String? {
        switch flow.step {
        case .permissions: return "\(grantedCount) of 3 allowed"
        case .practice where !flow.canFinish(facts): return "Agree to what is sent first"
        default: return nil
        }
    }

    // MARK: - Copy

    struct Copy { let title, subtitle: String }

    var copy: Copy {
        switch flow.step {
        case .agent: return Copy(title: "Pick your agent", subtitle: "It plans every step. Use an account already on this Mac, or set one up.")
        case .share: return Copy(title: "What is sent, and to whom", subtitle: "Nothing leaves your Mac until you agree.")
        case .permissions:
            return grantedCount == 3
                ? Copy(title: "All allowed", subtitle: "Freefall can see, hear and act. Nothing more to do here.")
                : Copy(title: "Let Freefall see, hear and act", subtitle: "Allowed ones fold away. Each button opens the right page in System Settings.")
        case .voice: return Copy(title: "Talk to it", subtitle: "Pick a speech model to keep your voice on this Mac. Answers appear written on screen.")
        case .practice: return Copy(title: "Try it safely", subtitle: "Optional. A practice app, right here; nothing on your Mac is touched.")
        }
    }

    @ViewBuilder var stepBody: some View {
        switch flow.step {
        case .agent: agentStep
        case .share: shareStep
        case .permissions: permissionsStep
        case .voice: voiceStep
        case .practice: practiceStep
        }
    }

    // MARK: - 1b. What is sent

    @ViewBuilder var shareStep: some View {
        VStack(alignment: .leading, spacing: 14) {
            // The disclosure itself, word for word (Disclosure.firstRun).
            Text(state.disclosureText)
                .font(T.title).foregroundStyle(P.ink)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
                .voiceLabel(state.disclosureText)
                .padding(16)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surfaceSunken))
                .overlay(alignment: .leading) {
                    RoundedRectangle(cornerRadius: Theme.Radius.bar).fill(P.action).frame(width: 4).padding(.vertical, 14)
                        .accessibilityHidden(true)
                }
            Text(Disclosure.onDeviceSpeech)
                .font(T.callout).foregroundStyle(P.ink2)
                .fixedSize(horizontal: false, vertical: true)
            if let new = state.disclosureNewLine {
                Label(new, systemImage: "exclamationmark.circle.fill")
                    .font(T.headline).foregroundStyle(P.ink)
            }
            HStack(spacing: 12) {
                Text("Share").font(T.label).foregroundStyle(P.ink2)
                Segments(label: "Share", options: [(CaptureMode.screen, "Whole screen"), (CaptureMode.app, "Private mode: one app")],
                           selection: $state.captureMode)
            }
            if state.captureMode == .app {
                privateAppRow
                Text(state.sendingText + ".").font(T.callout).foregroundStyle(P.ink2)
            } else {
                Text(Disclosure.privateModeHint + " Turn it on here or later in Settings > Privacy.")
                    .font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    var privateAppRow: some View {
        HStack(spacing: 10) {
            Text("App to share").font(T.label).foregroundStyle(P.ink2)
            Group {
                if isStatic {
                    FieldLook(text: state.privateApp.isEmpty ? "Pick an app" : state.privateApp, placeholder: state.privateApp.isEmpty,
                                menu: true).frame(width: 220)
                } else {
                    Picker("App to share", selection: $state.privateApp) {
                        Text("Pick an app").tag("")
                        ForEach(apps, id: \.self) { Text($0).tag($0) }
                    }
                    .labelsHidden().frame(width: 220)
                }
            }
            .voiceControl("App to share in Private mode", hint: "Only this app's windows are sent. The rest is blacked out.")
        }
    }

    // MARK: - 2. Permissions

    var axGranted: Bool { previewGrants?[0] ?? perms.accessibility }
    var screenGranted: Bool { previewGrants?[1] ?? perms.screen }
    var micGranted: Bool { previewGrants?[2] ?? (mic.status == .authorized) }
    var grants: [Bool] { [axGranted, screenGranted, micGranted] }
    var grantedCount: Int { grants.filter { $0 }.count }

    struct PermissionInfo {
        let icon, name, why, pane: String
    }

    static let permissionInfo = [
        PermissionInfo(icon: "hand.tap.fill", name: ControlPermission.name(),
                       why: "Press buttons and type for you. Stops the moment you touch the mouse.", pane: "Privacy_Accessibility"),
        PermissionInfo(icon: "rectangle.dashed.badge.record", name: "Screen Recording",
                       why: "See your screen, so it knows where to click.", pane: "Privacy_ScreenCapture"),
        PermissionInfo(icon: "mic.fill", name: "Microphone",
                       why: "Hear you while you hold the talk keys.", pane: "Privacy_Microphone"),
    ]

    @ViewBuilder var permissionsStep: some View {
        let focus = PermissionFocus.rows(grants)
        VStack(spacing: 10) {
            ForEach(0..<3, id: \.self) { i in
                if focus[i] == .done {
                    permissionDone(Self.permissionInfo[i])
                } else {
                    permissionRow(i, current: focus[i] == .current)
                }
            }
        }
        if grantedCount < 3 {
            Text("Not now? Continue, and turn them on later in Settings > Privacy. If macOS asks to quit and reopen, setup comes back here.")
                .font(T.callout).foregroundStyle(P.ink2).padding(.top, 12).fixedSize(horizontal: false, vertical: true)
        }
    }

    /// An allowed permission, folded to one line.
    func permissionDone(_ p: PermissionInfo) -> some View {
        HStack(spacing: 12) {
            Image(systemName: p.icon).font(T.icon(14, .semibold)).foregroundStyle(P.ink2)
                .frame(width: 28).accessibilityHidden(true)
            Text(p.name).font(T.headline).foregroundStyle(P.ink)
            Spacer()
            StatusTag(on: true, onText: "Allowed")
        }
        .padding(.horizontal, 14).padding(.vertical, 8)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surface))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radius.card).stroke(P.hairline, lineWidth: 1))
        .accessibilityElement(children: .ignore)
        .voiceLabel("\(p.name): allowed")
    }

    func permissionRow(_ i: Int, current: Bool) -> some View {
        let p = Self.permissionInfo[i]
        let isMic = i == 2
        let button = isMic && mic.status == .notDetermined ? "Allow" : "Open Settings"
        return HStack(spacing: 14) {
            Image(systemName: p.icon).font(T.icon(17, .semibold)).foregroundStyle(P.ink)
                .frame(width: 40, height: 40)
                .background(RoundedRectangle(cornerRadius: Theme.Radius.button).fill(P.surface))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 3) {
                Text(p.name).font(T.title).foregroundStyle(P.ink)
                Text(p.why).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                if isMic, let note = micNote { Text(note).font(T.label).foregroundStyle(P.ink) }
                if i == 0, let note = ControlPermission.note() {
                    Text(note).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                }
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 8)
            StatusTag(on: false, onText: "Allowed", offText: current ? "Next" : "Not yet")
                .accessibilityElement(children: .ignore)
                .voiceLabel("\(p.name): not allowed yet")
            Button(button) {
                if isMic {
                    Task { await mic.resolve { PermissionsModel.open(p.pane) } }
                } else {
                    PermissionsModel.open(p.pane)
                }
            }
            .buttonStyle(current ? AnyButtonStyle(PrimaryButton()) : AnyButtonStyle(SecondaryButton()))
            .disabled(isMic && mic.requesting)
            .voiceControl(button == "Allow" ? "Allow \(p.name)" : "Open System Settings for \(p.name)",
                       hint: button == "Allow" ? "macOS asks you once" : "Opens Privacy & Security > \(p.name). Turn on Freefall there.")
        }
        .padding(14)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surface))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radius.card).stroke(current ? P.action : P.hairline, lineWidth: current ? 1.5 : 1))
    }

    var micNote: String? {
        switch mic.status {
        case .denied: return "Turn on Freefall in Privacy & Security > Microphone."
        case .restricted: return "Your Mac restricts microphone access."
        default: return nil
        }
    }

    // MARK: - Practice (optional)

    @ViewBuilder var practiceStep: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 12) {
                Button { runGuide() } label: {
                    Label(guide == .idle ? "Show me" : "Run again", systemImage: "play.fill").labelStyle(.titleAndIcon)
                }
                .buttonStyle(SecondaryButton())
                .disabled(guide.running)
                .voiceControl(guide == .idle ? "Show me" : "Run again",
                           hint: "Freefall searches a practice directory in the picture above. Nothing on your Mac is touched.")
                Text(guide.caption).font(T.headline).foregroundStyle(P.ink2)
                    .voiceLabel("Practice: \(guide.caption)")
            }
            HStack(spacing: 10) {
                Button(hasKey ? "Or try a dry run on your own screen" : "Or try \u{201C}\(AppState.instantDemoText)\u{201D} on your screen") {
                    hasKey ? state.runDemo() : state.runInstantDemo()
                }
                .buttonStyle(LinkButton())
                .disabled(!flow.maySend(facts) || state.demo == .running)
                .voiceControl(hasKey ? "Try a dry run on your own screen" : "Try \(AppState.instantDemoText) on your screen",
                           hint: "Dry run: Freefall looks and plans on your real screen, and clicks nothing. Uses the model you picked.")
                if let line = demoLine { Text(line).font(T.callout).foregroundStyle(P.ink2).lineLimit(2) }
            }
            HStack(spacing: 12) {
                Text("Mode").font(T.label).foregroundStyle(P.ink2)
                Segments(label: "Mode", options: [(InputMode.background, "Background: acts for you"),
                                                    (.guide, "Guide: points, you click")],
                           selection: $state.mode)
            }
            VStack(alignment: .leading, spacing: 6) {
                safetyRow(lead: HStack(spacing: 4) { Keycap(text: "esc"); Keycap(text: "esc") },
                          text: "Press Esc twice to stop everything, any time.",
                          spoken: "Press Escape twice to stop everything, any time.")
                safetyRow(lead: Image(systemName: "hand.raised.fill").font(T.icon(16, .semibold)).foregroundStyle(P.ink),
                          text: "It asks first before sends, deletes, purchases, payments and passwords.")
            }
            VStack(spacing: 10) {
                SwitchRow(title: "Open Freefall at login", detail: launchNote,
                         isOn: Binding(get: { launchAtLogin }, set: { on in
                             state.loginItem.set(on)
                             launchAtLogin = state.loginItem.isOn
                             launchNote = state.loginItem.note
                         }), hint: "Starts Freefall when you log in")
                SwitchRow(title: "Remember my recent tasks", detail: "Kept on this Mac. A short summary goes with each request.",
                         isOn: $state.companion.memoryEnabled, hint: "Memory of your recent tasks and stated preferences")
            }
            .padding(12)
            .background(RoundedRectangle(cornerRadius: Theme.Radius.card).stroke(P.hairline, lineWidth: 1))
            openLine
        }
    }

    func safetyRow<Lead: View>(lead: Lead, text: String, spoken: String? = nil) -> some View {
        HStack(spacing: 12) {
            lead.frame(width: 78, alignment: .leading).accessibilityHidden(true)
            Text(text).font(T.headline).foregroundStyle(P.ink)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .accessibilityElement(children: .ignore)
        .voiceLabel(spoken ?? text)
    }

    /// How to open the bar later, also when the menu-bar icon hides behind the notch.
    /// Only a shortcut that works on this Mac is offered; a clash is said plainly.
    var openLine: some View {
        let open = state.workingOpenShortcut
        let fallback = "Open Freefall any time from its menu-bar icon, or open the app again from Finder."
        return VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 10) {
                if let open { Keycap(text: open.display, large: true) }
                Text(open == nil ? fallback : "opens Freefall from any app, even when its menu-bar icon is hidden.")
                    .font(T.headline).foregroundStyle(P.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let note = state.openShortcutNote {
                Label(note, systemImage: "exclamationmark.triangle.fill")
                    .font(T.callout).foregroundStyle(P.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .accessibilityElement(children: .ignore)
        .voiceLabel((open.map { "Press \($0.words) to open Freefall from any app, even when its menu-bar icon is hidden." }
                  ?? fallback) + (state.openShortcutNote.map { " " + $0 } ?? ""))
    }

    var demoLine: String? {
        switch state.demo {
        case .idle: return nil
        case .running: return state.brainNote ?? "Planning on your screen"
        case .done(let n, _): return state.demoInstant ? "Ran instantly. Dry run, nothing moved." : "Planned \(n) step\(n == 1 ? "" : "s"). Nothing was clicked."
        case .failed(let why): return why
        }
    }

    func runGuide() {
        guideTask?.cancel()
        guideTask = Task { @MainActor in
            for phase in GuidePhase.script {
                withAnimation(reduceMotion ? nil : .spring(response: 0.6, dampingFraction: 0.8)) { guide = phase }
                AccessibilityNotification.Announcement(phase.caption).post()
                do { try await Task.sleep(for: .milliseconds(reduceMotion ? 700 : 1100)) } catch { return }
            }
            if state.voiceOn { state.playTestReply("Found one result: Jev Lindqvist.") }
        }
    }

    // MARK: - Hero art

    @ViewBuilder var hero: some View {
        ZStack {
            Theme.Gradient.sky(scheme)
            switch flow.step {
            case .agent, .voice: EmptyView()
            case .share: ShareArt(recipients: state.shownRecipients, privateApp: state.captureMode == .app ? (state.sharedApp ?? "One app") : nil)
            case .permissions: PermissionsArt(granted: grants)
            case .practice: PracticeStage(phase: guide)
            }
        }
    }
}

/// A button style chosen at run time (the current permission is the primary one).
struct AnyButtonStyle: ButtonStyle {
    private let make: (Configuration) -> AnyView
    init<S: ButtonStyle>(_ style: S) { make = { AnyView(style.makeBody(configuration: $0)) } }
    func makeBody(configuration: Configuration) -> some View { make(configuration) }
}

// MARK: - The practice run

/// The scripted first try: Background mode on a practice directory drawn in
/// the window. No model, no capture, no event is posted.
enum GuidePhase: Int, CaseIterable {
    case idle, asked, clickField, typing, pressSearch, done

    static let script: [GuidePhase] = [.asked, .clickField, .typing, .pressSearch, .done]

    var running: Bool { self != .idle && self != .done }

    var caption: String {
        switch self {
        case .idle: return "Watch it search a practice app."
        case .asked: return "You said: search the directory for Jev."
        case .clickField: return "Clicking the search field"
        case .typing: return "Typing Jev"
        case .pressSearch: return "Pressing Search"
        case .done: return "Done. Your pointer never moved."
        }
    }
}

// MARK: - Environment

private struct OnboardingStaticKey: EnvironmentKey { static let defaultValue = false }

extension EnvironmentValues {
    /// True while rendering onboarding to PNG: AppKit-backed controls are
    /// drawn as lookalikes, which ImageRenderer can draw.
    var onboardingStatic: Bool {
        get { self[OnboardingStaticKey.self] }
        set { self[OnboardingStaticKey.self] = newValue }
    }
}

/// A text field or menu drawn in SwiftUI (PNG renderer only).
struct FieldLook: View {
    let text: String
    var placeholder = false
    var mono = false
    var menu = false
    var body: some View {
        HStack {
            Text(text).font(mono ? .system(.body, design: .monospaced) : .body)
                .foregroundStyle(placeholder ? P.ink2 : P.ink).lineLimit(1)
            Spacer(minLength: 4)
            if menu { Image(systemName: "chevron.up.chevron.down").font(T.icon(10, .semibold)).foregroundStyle(P.ink2) }
        }
        .padding(.horizontal, 8).frame(height: 26)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.small).fill(P.surface))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radius.small).stroke(P.hairlineStrong, lineWidth: 1))
    }
}
