import FreefallClient
import FreefallCore
import SwiftUI

/// Settings: opens at 700 x 520 and stretches. A sidebar, and one page of cards.
struct SettingsView: View {
    enum Pane: String, CaseIterable, Identifiable {
        case general = "General", voice = "Voice", models = "Models", safety = "Safety", shortcuts = "Shortcuts", privacy = "Privacy", about = "About"
        var id: String { rawValue }

        /// Up and down in the sidebar; it stops at the ends.
        func moved(_ by: Int) -> Pane {
            let all = Pane.allCases, i = all.firstIndex(of: self)! + by
            return all[min(max(i, 0), all.count - 1)]
        }
    }

    @ObservedObject var state: AppState
    @ViewState var pane: Pane? = .general
    @StateObject var mic = MicrophonePermission()
    @StateObject var appNotes = AppNotesModel()
    @ViewState var reportNote: String?
    @ViewState var noteApp = ""
    @ViewState var noteText = ""
    @ViewState var instructionsText = ""
    /// The app whose notes Remove is about to delete (asks first).
    @ViewState var removeNotesApp: String?

    var body: some View {
        HStack(spacing: 0) {
            sidebar
            Rectangle().fill(P.hairline).frame(width: 1)
            page.frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .tint(P.action)
        .background(P.surface)
        .frame(minWidth: 620, idealWidth: 700, maxWidth: .infinity, minHeight: 420, idealHeight: 520, maxHeight: .infinity)
    }

    var sidebar: some View {
        VStack(alignment: .leading, spacing: 2) {
            ForEach(Pane.allCases) { p in
                let on = p == (pane ?? .general)
                Button { pane = p } label: {
                    Text(p.rawValue).font(on ? T.headline : T.body).foregroundStyle(on ? P.accentText : P.ink)
                        .padding(.horizontal, 12).frame(maxWidth: .infinity, minHeight: 30, alignment: .leading)
                        .background(RoundedRectangle(cornerRadius: Theme.Radius.small).fill(on ? P.tint : Color.clear))
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .voiceControl(p.rawValue, hint: "Shows the \(p.rawValue) page")
                .accessibilityAddTraits(on ? .isSelected : [])
            }
            Spacer()
        }
        .padding(10).padding(.top, 4)
        .frame(width: 164)
        .background(P.surfaceSunken)
        .focusable()
        .focusEffectDisabled()
        .onMoveCommand { d in
            if d == .down { pane = (pane ?? .general).moved(1) }
            if d == .up { pane = (pane ?? .general).moved(-1) }
        }
    }

    @ViewBuilder var page: some View {
        switch pane ?? .general {
        case .general: general
        case .models: models
        case .safety: safety
        case .privacy: privacy
        case .shortcuts: shortcuts
        case .voice: voice
        case .about: about
        }
    }

    static func modeNote(_ m: InputMode) -> String {
        switch m {
        case .dryRun: return "Shows the plan. Clicks and types nothing."
        case .background: return "Works in your apps while you keep going."
        case .drive: return "Uses your real mouse and keyboard."
        case .guide: return "Points and explains. You do the clicking."
        }
    }

    var general: some View {
        CardPage(title: "General") {
            Card {
                VStack(alignment: .leading, spacing: 8) {
                    RowLabel(title: "Input mode", detail: Self.modeNote(state.mode))
                    ModeSegments(mode: $state.mode, driveAllowed: state.driveConsent)
                }
                SettingRow(title: "Speed", detail: "Careful waits for the screen to settle after every step.") {
                    Segments(label: "Speed", options: [(0.0, "Careful"), (0.5, "Balanced"), (1.0, "Fast")],
                             selection: Binding(get: { (state.speed * 2).rounded() / 2 }, set: { state.speed = $0 })).frame(width: 230)
                }
                ToggleRow(title: "Keep the orb on screen", detail: "Off: it shows only while Freefall is doing something, with Stop beside it.",
                          isOn: $state.showBuddy)
                SettingRow(title: "Where the orb rests", detail: "Or drag it there.") {
                    DropDown(label: "Orb place", options: OrbPlace.allCases.map { ($0, $0.title) }, selection: $state.orbPlace)
                }
                ToggleRow(title: "Show Freefall in the Dock", detail: "Click its Dock icon to open the bar.", isOn: $state.showInDock)
                ToggleRow(title: "Draw on my screen", detail: "Boxes, arrows and written answers. Esc clears them.", isOn: $state.drawingOn)
                ToggleRow(title: "Let the model see its drawings", detail: "So it can check where it drew. Never in Private mode.", isOn: $state.drawingsVisible)
                SettingRow(title: "Pointer speed", detail: "How fast the drop flies to what it points at.") {
                    Segments(label: "Pointer speed", options: [(Theme.Buddy.Speed.slow, "Slow"), (.normal, "Normal"), (.fast, "Fast")],
                             selection: $state.cursorSpeed).frame(width: 230)
                }
            }
            startupCard
            Card {
                SettingRow(title: "Setup", detail: "Your settings and choices stay.") {
                    Button("Run it again") { state.runOnboarding() }.accessibilityHint("Opens the first setup from the start")
                }
            }
        }
    }

    var safety: some View {
        CardPage(title: "Safety") {
            Card {
                SettingRow(title: "Ask before risky steps",
                           detail: "Sending, deleting, paying, passwords. A yes covers that one step, and only while the window stays the same.") {
                    Text("Always on").font(T.label).foregroundStyle(P.landed)
                }
                SettingRow(title: "Time to answer", detail: "How long a question waits. No answer always means no.") {
                    DropDown(label: "Time to answer", options: stride(from: 10, through: 50, by: 10).map { ($0, "\($0) seconds") },
                             selection: Binding(get: { Int((Double(state.countdown) / 10).rounded()) * 10 }, set: { state.countdown = $0 }), width: 140)
                }
                ToggleRow(title: "Allow Drive mode", detail: "Uses your real mouse and keyboard.", isOn: $state.driveConsent)
                SettingRow(title: "Stop everything", detail: "Always on.") { HStack(spacing: 6) { Keycap(text: "Esc"); Keycap(text: "Esc") } }
            }
            Card("How it acts") {
                SettingRow(title: "Action speed", detail: state.actionSpeed.note) {
                    Segments(label: "Action speed", options: ActionSpeed.allCases.map { ($0, $0.title) }, selection: $state.actionSpeed).frame(width: 250)
                }
                SettingRow(title: "Pointer tolerance", detail: state.pointerTolerance.note + " Used in Drive and Dry-run.") {
                    Segments(label: "Pointer tolerance", options: PointerTolerance.allCases.map { ($0, $0.title) }, selection: $state.pointerTolerance).frame(width: 250)
                }
            }
        }
    }

    var statusLine: (String, Color) {
        switch state.status {
        case .connected: return ("Connected", P.landed)
        case .connecting: return ("Connecting", P.hold)
        case .unreachable: return ("Not reachable", P.cutaway)
        case .off: return ("Not connected", P.ink2)
        }
    }

    @ViewState var keyDraft = KeychainDraft()
    @ViewState var keyAccount = "OPENAI_API_KEY"

    var models: some View {
        CardPage(title: "Models") {
            Card {
                SettingRow(title: "Provider", detail: BrainLaunch.provider(named: state.provider).keyHint) {
                    DropDown(label: "Provider", options: BrainLaunch.providers.map { ($0.name, $0.name) },
                             selection: Binding(get: { state.provider }, set: { name in
                                 state.selectProvider(name)
                                 state.brainSettingsChanged()
                             }))
                }
                ModelPickerWithCustom(provider: state.provider, model: state.model) { model in
                    state.model = model
                    state.brainSettingsChanged()
                }
                if !ModelPicksNote(provider: state.provider, model: state.model).lines.isEmpty {
                    ModelPicksNote(provider: state.provider, model: state.model)
                }
                HStack(spacing: 14) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Connection").font(T.headline).foregroundStyle(P.ink)
                        StatusLine(text: statusLine.0, color: statusLine.1)
                    }
                    .accessibilityElement(children: .combine)
                    Spacer(minLength: 8)
                    Button("Check again") { state.connect() }.disabled(state.status == .connecting || state.status == .connected)
                        .accessibilityLabel("Check the connection again")
                }
                if let note = state.brainNote { NoteRow(note) }
            }
            Card("ChatGPT plan") { ChatGPTPlanRow(state: state) }
            Card("API keys") {
                SettingRow(title: "Key") {
                    DropDown(label: "Key", options: BrainLaunch.keyAccounts.map { ($0, $0) }, selection: $keyAccount, width: 240)
                        .onChange(of: keyAccount) { _, _ in keyDraft = KeychainDraft() }
                }
                if KeychainStore.has(account: keyAccount) && !keyDraft.replacing {
                    SettingRow(title: "Saved in Keychain") { Button("Replace") { keyDraft.beginReplacement() } }
                } else {
                    HStack(spacing: 10) {
                        SecureField("Paste the key", text: $keyDraft.value).accessibilityLabel("Paste the key").modifier(FieldBox())
                        Button("Save") {
                            if keyDraft.save(using: { KeychainStore.save($0, account: keyAccount) }) {
                                state.keySaved(account: keyAccount)
                            }
                        }.disabled(!keyDraft.canSave)
                    }
                }
                if keyDraft.saveFailed { NoteRow("Could not save to Keychain. Try again.", color: P.cutaway) }
                NoteRow("Keys stay in your login Keychain. Freefall gives the picked model's key (and the OpenAI key, for voice) only to the brain it starts on this Mac: never over the network, never to files or logs.")
            }
            Card("Brain") {
                ToggleRow(title: "Start the brain automatically", detail: "When nothing answers at a local address, Freefall starts one with your model and keys. One you start yourself uses its own.",
                          isOn: $state.autoStartBrain)
                SettingRow(title: "Address") {
                    TextField("", text: $state.brainURL).labelsHidden().accessibilityLabel("Brain address").modifier(FieldBox())
                        .frame(minWidth: 230, maxWidth: 340)
                }
            }
        }
    }

    var privacy: some View {
        CardPage(title: "Privacy") {
            Card {
                SettingRow(title: "Share", detail: state.captureMode == .screen ? "The model sees every window on this screen." : "The model sees one app. The rest is blacked out.") {
                    DropDown(label: "Share", options: [(CaptureMode.screen, "Whole screen"), (.app, "Private mode: one app")], selection: $state.captureMode)
                }
                if state.captureMode == .app {
                    SettingRow(title: "App to share") {
                        DropDown(label: "App to share", options: [("", "Pick an app")] + Self.appChoices(state.privateApp).map { ($0, $0) }, selection: $state.privateApp)
                    }
                }
                NoteRow(([state.sendingText + "."]
                         + (state.captureMode == .app ? ["Freefall reads and acts in that app only, including its list of controls."] : [])
                         + (state.companion.memoryEnabled ? [state.shownRecipients.isEmpty ? Disclosure.memoryLocal : Disclosure.memorySent] : [])
                         + (appNotes.answer.enabled && !appNotes.answer.apps.isEmpty ? [Disclosure.appNotesLine(recipient: state.notesRecipient)] : [])
                         + (appNotes.answer.enabled && !(appNotes.answer.instructions ?? "").isEmpty ? [Disclosure.instructionsLine(recipient: state.notesRecipient)] : []))
                    .joined(separator: " "))
                ToggleRow(title: "Let the model see Freefall", detail: "Off: the orb, its cards and the bar are left out of what it sees.", isOn: $state.letModelSeeFreefall)
            }
            permissionsCard
            memoryCard
            instructionsCard
            appNotesCard
        }
    }

    var permissionsCard: some View {
        let granted = state.currentPermissions()
        return Card("Permissions") {
            permissionRow("Screen Recording", granted.screenRecordingWorks, off: "Off. It can't see your screen") { PermissionsModel.open("Privacy_ScreenCapture") }
            permissionRow(ControlPermission.name(), granted.accessibility, off: "Off. Actions won't work") { PermissionsModel.open("Privacy_Accessibility") }
            permissionRow("Microphone", mic.status == .authorized, off: "Off. Only needed to talk",
                          button: mic.status == .notDetermined ? "Allow" : "Open") {
                Task { await mic.resolve { PermissionsModel.open("Privacy_Microphone") } }
            }
            .disabled(mic.requesting)
            if let note = ControlPermission.note() { NoteRow(note) }
            if let stale = InputReadiness.staleGrantNote(granted) { NoteRow(stale) }
        }
        .onAppear { mic.refresh() }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in mic.refresh() }
    }

    /// Running apps for the Private mode picker, keeping the saved one listed.
    static func appChoices(_ saved: String) -> [String] {
        var apps = AppState.shareableApps()
        if !saved.isEmpty, !apps.contains(saved) { apps.insert(saved, at: 0) }
        return apps
    }

    func permissionRow(_ name: String, _ ok: Bool, off: String, button: String = "Open", action: @escaping () -> Void) -> some View {
        HStack(spacing: 14) {
            VStack(alignment: .leading, spacing: 2) {
                Text(name).font(T.headline).foregroundStyle(P.ink)
                StatusLine(text: ok ? "On" : off, color: ok ? P.landed : P.hold)
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 8)
            Button(button, action: action).accessibilityLabel("\(button) \(name)")
        }
    }

    var shortcuts: some View {
        CardPage(title: "Shortcuts") {
            Card {
                SettingRow(title: "Hold to talk") {
                    ShortcutRecorder(name: "Hold to talk", current: state.companion.talk, others: [state.companion.stop, state.companion.open],
                                     clearable: false) { s in
                        if let s { state.companion.talk = s }
                    }
                }
                SettingRow(title: "Open Freefall", detail: "Opens the bar, or goes to a question that is open.") {
                    ShortcutRecorder(name: "Open Freefall", current: state.companion.open, others: [state.companion.talk, state.companion.stop],
                                     clearable: true) { s in
                        state.companion.open = s
                    }
                }
                if let note = state.openShortcutNote { NoteRow(note, color: P.cutaway) }
                SettingRow(title: "Stop everything", detail: "Always on. It cannot be changed.") { HStack(spacing: 6) { Keycap(text: "Esc"); Keycap(text: "Esc") } }
                SettingRow(title: "Also stop with") {
                    ShortcutRecorder(name: "Also stop with", current: state.companion.stop, others: [state.companion.talk, state.companion.open],
                                     clearable: true) { s in
                        state.companion.stop = s
                    }
                }
                SettingRow(title: "On a question", detail: "Tab moves to the other button. It starts on Cancel.") {
                    HStack(spacing: 6) { Keycap(text: "Tab"); Keycap(text: "Return"); Keycap(text: "Esc") }
                }
                if let note = state.shortcutNote { NoteRow(note, color: P.cutaway) }
                if state.companion.talk != .defaultTalk {
                    Button("Restore ⌃Space") { state.companion.talk = .defaultTalk }.buttonStyle(LinkButton())
                }
            }
            NoteRow("Shortcuts macOS already uses, such as Spotlight and screenshots, are refused.").padding(.leading, 2)
        }
    }

    @ViewState var microphoneList: [AudioInputDevice] = []

    var microphoneOptions: [(value: String, title: String)] {
        var o = [(value: "", title: "System default")] + microphoneList.map { (value: $0.uid, title: $0.name) }
        if let uid = state.companion.microphoneUID, MicrophoneChoice.resolve(uid: uid, in: microphoneList) == nil {
            o.append((uid, "Not connected (system default)"))
        }
        return o
    }

    var voice: some View {
        CardPage(title: "Voice") {
            Card {
                SettingRow(title: "Microphone", detail: "On only while you hold the talk keys, or while Live is on.") {
                    DropDown(label: "Microphone", options: microphoneOptions,
                             selection: Binding(get: { state.companion.microphoneUID ?? "" }, set: { state.companion.microphoneUID = $0.isEmpty ? nil : $0 }))
                }
                SettingRow(title: "Language", detail: "The language you speak.") {
                    DropDown(label: "Language", options: BrainLaunch.Voice.languages.map { ($0.code, $0.name) },
                             selection: Binding(get: { state.voiceLanguage }, set: { code in
                                 state.voiceLanguage = code
                                 state.brainSettingsChanged()
                             }))
                }
                ToggleRow(title: "Speak replies", detail: "Answers are always written on screen. This reads them out loud too.", isOn: $state.voiceOn)
                if state.voiceOn {
                    SettingRow(title: "Voice engine", detail: replyNote) {
                        DropDown(label: "Voice engine", options: [(SpeechSettings.Engine.system, "On this Mac"), (.openai, "OpenAI (cloud)")], selection: $state.voiceEngine)
                            .onChange(of: state.voiceEngine) { _, _ in state.voiceName = "" }
                    }
                    SettingRow(title: "Reading voice") {
                        DropDown(label: "Reading voice", options: [("", "Default")] + (state.voiceEngine == .system
                                     ? SystemSpeech.voices.map { ($0.id, $0.name) } : SpeechSettings.cloudVoices.map { ($0, $0.capitalized) }),
                                 selection: $state.voiceName)
                    }
                    SettingRow(title: "Voice speed") {
                        Slider(value: $state.voiceRate, in: 0...1).labelsHidden().frame(width: 220).accessibilityLabel("Voice speed")
                    }
                    SettingRow(title: "Test") {
                        Button("Play a test reply") { state.playTestReply() }
                            .accessibilityHint("Speaks one sample line in the chosen voice. No microphone needed.")
                    }
                }
            }
            SpeechRecognitionSection(state: state)
            Card("Your own speech server") {
                ToggleRow(title: "Use a Whisper server on this Mac",
                          detail: "Your speech goes to \(BrainLaunch.Voice.localURL), never to a cloud service. The text still goes to your model. Live stays off while this is on. The README says how to set it up."
                              + (LocalSpeechModel.named(state.speechModel).map { " \($0.name) is picked above, so Live stays off even with this off." } ?? ""),
                          isOn: Binding(get: { state.voiceLocal }, set: { on in state.setVoiceLocal(on) }))
            }
        }
        .onAppear { microphoneList = state.microphones.inputDevices() }
    }

    var replyNote: String {
        if state.voiceEngine == .system { return "Nothing leaves your computer. Esc stops it at once." }
        return KeychainStore.has(account: "OPENAI_API_KEY") ? "Each reply's text goes to OpenAI with your key. Esc stops it at once."
            : "Needs an OpenAI key (Models page). Until then replies are spoken on this Mac."
    }

    @ViewState var launchAtLogin = false
    @ViewState var launchNote: String?

    var startupCard: some View {
        Card("Startup") {
            ToggleRow(title: "Open at login", detail: launchNote, isOn: Binding(get: { launchAtLogin }, set: { on in
                state.loginItem.set(on)
                launchAtLogin = state.loginItem.isOn
                launchNote = state.loginItem.note
            }))
            ToggleRow(title: "Check for updates once a day", detail: "Asks GitHub for a newer signed release and only tells you. Nothing downloads without your OK.",
                      isOn: $state.updateDaily)
        }
        .onAppear {
            launchAtLogin = state.loginItem.isOn
            launchNote = state.loginItem.note
        }
    }

    @ViewState var memoryContents = MemoryStore.Contents()

    var memoryCard: some View {
        Card("Memory") {
            ToggleRow(title: "Remember tasks", detail: "Kept only on this Mac, in ~/.freefall/memory.json. A short summary goes to your model with each request.",
                      isOn: $state.companion.memoryEnabled)
            ForEach(memoryContents.preferences) { e in
                SettingRow(title: "Preference") { Text(e.text).font(T.callout).foregroundStyle(P.ink2).lineLimit(2).textSelection(.enabled) }
            }
            ForEach(memoryContents.tasks) { e in
                SettingRow(title: "Task") { Text(e.text).font(T.callout).foregroundStyle(P.ink2).lineLimit(1).truncationMode(.middle).textSelection(.enabled) }
            }
            SettingRow(title: memoryContents.isEmpty ? "Nothing remembered yet" : "Clear everything above") {
                Button("Clear memory") {
                    state.clearMemory()
                    memoryContents = state.memory.load()
                }
                .disabled(memoryContents.isEmpty)
            }
        }
        .onAppear { memoryContents = state.memory.load() }
    }

    /// Standing instructions for every task, kept with the per-app notes.
    var instructionsCard: some View {
        let length = AppNotes.instructionsLength(instructionsText)
        let saved = appNotes.answer.instructions ?? ""
        return Card("Your instructions") {
            NoteRow("Preferences for every task, such as \"Always use metric units\". They never turn questions off. " + Disclosure.instructionsLine(recipient: state.notesRecipient))
            TextField("Your instructions", text: $instructionsText, prompt: Text("Empty: none"), axis: .vertical)
                .lineLimit(2...6).labelsHidden().accessibilityLabel("Your instructions").modifier(FieldBox())
            HStack(spacing: 10) {
                Text("\(length) of \(AppNotes.maxInstructions)").font(T.callout)
                    .foregroundStyle(length > AppNotes.maxInstructions ? P.cutaway : P.ink2)
                Spacer(minLength: 8)
                Button("Save") { appNotes.saveInstructions(instructionsText) }
                    .accessibilityLabel("Save your instructions")
                    .disabled(appNotes.working || length > AppNotes.maxInstructions
                              || instructionsText.trimmingCharacters(in: .whitespacesAndNewlines) == saved)
            }
        }
        // The stored text fills the field when it arrives or changes.
        .onChange(of: saved, initial: true) { _, now in instructionsText = now }
    }

    /// Per-app notes (#143): the brain keeps them and sends an app's notes
    /// only while that app is the one Freefall works in or the one in front.
    var appNotesCard: some View {
        Card("Notes for one app") {
            NoteRow("Instructions for one app only, such as how to sign your emails. They are sent only while that app is in use, and never turn questions off. " + Disclosure.appNotesLine(recipient: state.notesRecipient))
            if !appNotes.answer.enabled { NoteRow("Notes are off in the brain's config (app_notes = false), so none are sent.") }
            ForEach(appNotes.answer.appNames, id: \.self) { app in
                HStack(alignment: .top, spacing: 14) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(app).font(T.headline).foregroundStyle(P.ink)
                        // Keyed by position, never by the text: two equal notes
                        // would make SwiftUI log a fault that quotes them.
                        ForEach(Array((appNotes.answer.apps[app] ?? []).enumerated()), id: \.offset) { _, line in
                            Text(line).font(T.callout).foregroundStyle(P.ink2).lineLimit(2).textSelection(.enabled)
                        }
                    }
                    Spacer(minLength: 8)
                    Button("Remove") { removeNotesApp = app }
                        .disabled(appNotes.working)
                }
            }
            SettingRow(title: "App") {
                DropDown(label: "App", options: [("", "Choose a running app")] + appNotes.choices.map { ($0, $0) }, selection: $noteApp)
            }
            HStack(spacing: 10) {
                TextField("Note", text: $noteText, prompt: Text("One line, up to 200 characters")).labelsHidden().accessibilityLabel("Note for this app").modifier(FieldBox())
                Button("Add note") {
                    appNotes.add(app: noteApp, note: noteText) { ok in if ok { noteText = "" } }
                }
                .disabled(appNotes.working || noteApp.isEmpty || noteText.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            if let why = appNotes.error { NoteRow(why, color: P.cutaway) }
        }
        .confirmationDialog(
            "Remove all notes for \(removeNotesApp ?? "this app")?",
            isPresented: Binding(get: { removeNotesApp != nil }, set: { if !$0 { removeNotesApp = nil } }),
            titleVisibility: .visible
        ) {
            Button("Remove all notes", role: .destructive) {
                if let app = removeNotesApp { appNotes.remove(app: app) }
                removeNotesApp = nil
            }
            Button("Cancel", role: .cancel) { removeNotesApp = nil }
        } message: {
            Text("Every note for this app is deleted. This cannot be undone.")
        }
        .onAppear {
            appNotes.refreshChoices()
            appNotes.refresh()
        }
    }

    var about: some View {
        CardPage(title: "About") {
            Card {
                HStack(spacing: 12) {
                    DropMark(size: 32)
                    RowLabel(title: "Freefall", detail: "Version \(Freefall.version). Open source, works with any model.")
                }
                SettingRow(title: "Updates") { Button("Check for updates") { state.checkForUpdates() } }
                SettingRow(title: "Something not working?", detail: DiagnosticReport.contents) {
                    HStack(spacing: 8) {
                        if let reportNote { Text(reportNote).font(T.callout).foregroundStyle(P.ink2) }
                        Button("Copy a report") { reportNote = state.pasteboard.write(state.diagnosticReport()) ? "Copied" : "Could not copy" }
                    }
                }
            }
        }
    }
}

/// A dot and a few words: On, Connected, Off.
struct StatusLine: View {
    let text: String
    let color: Color
    var body: some View {
        HStack(spacing: 5) {
            Circle().fill(color).frame(width: 7, height: 7).accessibilityHidden(true)
            Text(text).font(T.callout).foregroundStyle(color)
        }
    }
}

/// Presets are suggestions, not an account-specific availability promise.
/// A custom ID is applied only on Return or Use, avoiding a brain restart on each keystroke.
struct ModelPickerWithCustom: View {
    let provider: String
    let model: String
    /// Settings rows with labels; false: only the controls, for the setup page.
    var rows = true
    let select: (String) -> Void
    @ViewState var draft = ""
    /// "Other…" was picked: show the field for an ID the list does not have.
    @ViewState var typing = false
    private static let other = " other"

    private var choices: [String] {
        BrainLaunch.models(for: BrainLaunch.provider(named: provider).vendor, current: model)
    }

    var body: some View {
        Group {
            if rows {
                SettingRow(title: "Model", detail: provider == ChatGPTPlan.providerName
                               ? "A model your plan does not include fails with a clear message." : nil) { picker }
                if typing { SettingRow(title: "Model ID") { customField } }
            } else {
                VStack(alignment: .leading, spacing: 6) {
                    picker
                    if typing { customField }
                }
            }
        }
        .onChange(of: provider) { _, _ in (draft, typing) = ("", false) }
    }

    private var picker: some View {
        DropDown(label: "Model for \(provider)", options: choices.map { ($0, BrainLaunch.modelLabel($0)) } + [(Self.other, "Other\u{2026}")],
                 selection: Binding(get: { typing ? Self.other : model }, set: { picked in
                     typing = picked == Self.other
                     if !typing { select(picked) }
                 }))
    }

    private var customField: some View {
                    HStack(spacing: 8) {
                        TextField("", text: $draft, prompt: Text("Exact ID from the provider"))
                            .labelsHidden().modifier(FieldBox())
                            .frame(minWidth: 180, maxWidth: 260)
                            .onSubmit(applyCustom)
                            .accessibilityLabel("Custom model ID for \(provider)")
                        Button("Use", action: applyCustom)
                            .disabled(BrainLaunch.customModelID(draft) == nil)
                            .accessibilityLabel("Use custom model for \(provider)")
                    }
    }

    private func applyCustom() {
        guard let id = BrainLaunch.customModelID(draft) else { return }
        select(id)
        (draft, typing) = ("", false)  // it is in the list now, selected
    }
}
