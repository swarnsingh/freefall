import AppKit
import Combine
import FreefallClient
import FreefallCore
import SwiftUI

/// What the orb shows, from what AppState and the overlay already publish.
/// The overlay moves 60 times a second; only real changes reach this view.
@MainActor
final class OrbModel: ObservableObject {
    @Published private(set) var label: OrbLabel?
    @Published private(set) var level = 0.0
    @Published private(set) var barOpen = false
    @Published var draft = ""
    /// Why the words in the bar were not taken.
    @Published private(set) var hint: String?
    let state: AppState
    private var watch: [AnyCancellable] = []

    init(state: AppState) {
        self.state = state
        let m = state.overlay.model
        let changes: [AnyPublisher<Void, Never>] = [
            state.$listening.void, state.$live.void, state.$status.void, state.$tasks.void, state.$ending.void, state.$label.void,
            m.$state.removeDuplicates().void, m.$labelText.removeDuplicates().void, m.$confirm.map { $0?.id }.removeDuplicates().void,
        ]
        watch = [
            Publishers.MergeMany(changes).receive(on: DispatchQueue.main)  // the properties are set by then
                .sink { [weak self] in MainActor.assumeIsolated { self?.refresh() } },
            m.$micLevel.map { ($0 * 20).rounded() / 20 }.removeDuplicates().receive(on: DispatchQueue.main)
                .sink { [weak self] v in MainActor.assumeIsolated { self?.level = v } },
        ]
        refresh()
    }

    /// For pictures: one fixed state, watching nothing.
    init(sample: OrbLabel?, open: Bool, state: AppState) {
        self.state = state
        label = sample
        barOpen = open
        level = 0.6
    }

    static func facts(_ s: AppState) -> OrbLabel.Facts {
        var f = OrbLabel.Facts()
        let m = s.overlay.model
        f.waitingForYes = m.confirm != nil
        f.listening = s.listening
        f.connected = s.status == .connected
        f.connecting = s.status == .connecting
        f.queued = !s.pendingText.isEmpty
        f.job = s.current?.title
        f.thinking = m.state == .thinking || m.state == .working
        f.live = s.live
        f.ending = s.ending
        // The companion's short lines: an error, or a stop that caught a step half way.
        if m.state == .error || m.state == .paused { f.notice = m.labelText }
        return f
    }

    func refresh() {
        let l = OrbLabel.now(Self.facts(state))
        if l != label { label = l }
    }

    var orbState: BuddyState {
        switch label?.tone {
        case nil: return .idle
        case .listening?: return .listening
        case .working?: return .working
        case .waiting?: return .waiting
        case .done?: return .done
        case .stopped?: return .paused
        case .problem?: return .error
        }
    }

    func open() { barOpen = true; hint = nil }
    func close() { barOpen = false; hint = nil }

    /// Return in the bar: answers the open question, else sends the request.
    /// While a job runs the words go to it, so a job can be changed midway.
    func submit() {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        if state.overlay.model.confirm != nil {
            switch BarAnswer.read(text) {
            case .yes: state.overlay.model.answerConfirm(true, source: .key)
            case .no: state.overlay.model.answerConfirm(false)
            case .unclear:
                hint = "Answer the question first: yes or no."
                return
            }
            draft = ""
            close()
            return
        }
        guard state.ask(text) else {
            hint = "Not sent. Fix the problem shown, then press Return again."
            return  // the words stay
        }
        if state.draft == text { state.draft = "" }
        draft = ""
        close()
    }

    func stop() {
        state.stopFromOrb()
        refresh()
    }
}

private extension Publisher where Failure == Never {
    var void: AnyPublisher<Void, Never> { map { _ in () }.eraseToAnyPublisher() }
}

struct OrbHUD: View {
    @ObservedObject var model: OrbModel
    var openMore: () -> Void = {}
    var openSettings: () -> Void = {}
    @FocusState private var typing: Bool

    var body: some View {
        VStack(spacing: 4) {
            Button { model.barOpen ? model.close() : model.open() } label: { OrbView(state: model.orbState, level: model.level) }
                .buttonStyle(.plain)
                .help("Click to type. Hold \(model.state.companion.talk.display) to talk.")
                .voiceControl("Freefall", hint: model.barOpen ? "Close the bar" : "Open the bar to type",
                              value: model.label?.text ?? "Ready")
            if model.barOpen {
                bar
            } else if let l = model.label {
                pill(l)
            }
        }
        .padding(.horizontal, 14).padding(.bottom, 16)  // room for the shadows
        .fixedSize()
        .animation(Theme.Motion.snappy, value: model.barOpen)
        .animation(Theme.Motion.snappy, value: model.label)
    }

    private func pill(_ l: OrbLabel) -> some View {
        HStack(spacing: 9) {
            mark(l)
            Text(l.text).font(T.label).foregroundStyle(P.ink).lineLimit(1).truncationMode(.tail)
                .frame(maxWidth: 280).fixedSize(horizontal: true, vertical: false)
                .voiceLabel("Freefall: \(l.text)")
            if l.canStop { StopButton(action: model.stop) }
        }
        .padding(.leading, 14).padding(.trailing, l.canStop ? 5 : 14)
        .frame(height: 34)
        .floatingPill()
    }

    @ViewBuilder private func mark(_ l: OrbLabel) -> some View {
        switch l.tone {
        case .listening, .working: LevelBars(level: model.level, active: l.tone == .listening)
        case .waiting: Image(systemName: "hand.raised.fill").font(T.icon(12)).foregroundStyle(P.hold)
        case .done: Image(systemName: "checkmark").font(T.icon(12, .bold)).foregroundStyle(P.landed)
        case .stopped: Image(systemName: "stop.fill").font(T.icon(11)).foregroundStyle(P.ink2)
        case .problem: Image(systemName: "exclamationmark.triangle.fill").font(T.icon(12)).foregroundStyle(P.cutaway)
        }
    }

    private var bar: some View {
        VStack(spacing: 0) {
            HStack(spacing: 6) {
                TextField("Talk or type", text: $model.draft)
                    .textFieldStyle(.plain).font(T.body).foregroundStyle(P.ink)
                    .focused($typing)
                    .onSubmit(model.submit)
                    .voiceControl("Talk or type", hint: "Return sends it to Freefall")
                if let l = model.label { mark(l).padding(.horizontal, 4) }
                IconButton(icon: "mic.fill", label: model.state.listening ? "Stop listening" : "Talk") {
                    model.state.listening ? model.state.stopListening() : model.state.startListening()
                }
                IconButton(icon: "ellipsis", label: "More: recent work, mode and Live") { model.close(); openMore() }
                IconButton(icon: "gearshape", label: "Settings") { model.close(); openSettings() }
                if model.label?.canStop == true { StopButton(action: model.stop) }
            }
            .padding(.leading, 18).padding(.trailing, 8)
            .frame(height: 48)
            if let hint = model.hint {
                Text(hint).font(T.callout).foregroundStyle(P.hold).padding(.bottom, 10).voiceLabel(hint)
            }
        }
        .frame(width: 520)
        .floatingPill(RoundedRectangle(cornerRadius: Theme.Radius.pill))
        .onAppear { typing = true }
        .onExitCommand { model.close() }
    }
}

/// Holds the orb window: where it is, and when it is there.
@MainActor
final class OrbController {
    let model: OrbModel
    let panel = OrbPanel()
    private let state: AppState
    private var watch: [AnyCancellable] = []
    private var screen: NSScreen?
    private(set) var cards: CardController!

    init(state: AppState, openMore: @escaping () -> Void, openSettings: @escaping () -> Void) {
        self.state = state
        model = OrbModel(state: state)
        let host = NSHostingView(rootView: OrbHUD(model: model, openMore: openMore, openSettings: openSettings))
        host.sizingOptions = [.intrinsicContentSize]
        panel.contentView = host
        watch = [
            NotificationCenter.default.publisher(for: NSView.frameDidChangeNotification, object: host).sink { [weak self] _ in
                MainActor.assumeIsolated { self?.place() }
            },
            Publishers.MergeMany(model.$label.map { _ in () }.eraseToAnyPublisher(), model.$barOpen.map { _ in () }.eraseToAnyPublisher(),
                                 model.$hint.map { _ in () }.eraseToAnyPublisher(),
                                 state.$showBuddy.map { _ in () }.eraseToAnyPublisher(), state.$onboarded.map { _ in () }.eraseToAnyPublisher(),
                                 state.$orbPlace.map { _ in () }.eraseToAnyPublisher(), state.$letModelSeeFreefall.map { _ in () }.eraseToAnyPublisher(),
                                 NotificationCenter.default.publisher(for: NSApplication.didChangeScreenParametersNotification).map { _ in () }.eraseToAnyPublisher())
                .receive(on: DispatchQueue.main).sink { [weak self] in MainActor.assumeIsolated { self?.update() } },
        ]
        update()
        cards = CardController(state: state, orbFrame: { [panel] in panel.frame }, openBar: { [weak self] in self?.openBar() })
    }

    /// The orb stays while it is wanted, and comes by itself while anything
    /// runs, so Stop is always on the screen.
    static func shows(onboarded: Bool, keep: Bool, busy: Bool, open: Bool) -> Bool { busy || open || (onboarded && keep) }

    func update() {
        panel.sharingType = state.letModelSeeFreefall ? .readOnly : .none
        if screen == nil || !NSScreen.screens.contains(screen!) { screen = NSScreen.main }
        guard Self.shows(onboarded: state.onboarded, keep: state.showBuddy, busy: model.label != nil, open: model.barOpen) else {
            panel.orderOut(nil)
            return
        }
        place()
        if !panel.isVisible { panel.orderFrontRegardless() }
        if model.barOpen, !panel.isKeyWindow { panel.makeKeyAndOrderFront(nil) }  // typing goes to the bar
    }

    private func place() {
        guard let host = panel.contentView, let screen else { return }
        let f = state.orbPlace.frame(size: host.fittingSize, visible: screen.visibleFrame)
        if panel.frame != f { panel.setFrame(f, display: true) }
        // The Drop flies out of the orb: its middle, in the overlay's coordinates.
        let main = NSScreen.screens.first?.frame.height ?? 0
        state.overlay.model.home = CGPoint(x: f.midX, y: main - f.maxY + 28)
    }

    func openBar() {
        let at = NSEvent.mouseLocation
        screen = NSScreen.screens.first { NSMouseInRect(at, $0.frame, false) } ?? NSScreen.main
        model.open()
        update()
        panel.makeKeyAndOrderFront(nil)
    }

    func toggleBar() {
        if model.barOpen { model.close() } else if !cards.takeKeyboard() { openBar() }
    }
}
