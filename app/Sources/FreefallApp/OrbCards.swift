import AppKit
import Combine
import FreefallClient
import FreefallCore
import SwiftUI

/// The one dark card on the screen: a question before a risky step, what
/// changed after a yes, how a job failed, or an answer. In that order.
enum OrbCard: Equatable {
    case review(id: String, card: ReviewCard, ends: Double)
    case changed(String)
    case failed(OrbLabel.Ending, why: String?)
    case answer(String, choices: [String])

    var isReview: Bool { if case .review = self { return true } else { return false } }
}

@MainActor
final class CardModel: ObservableObject {
    struct Choice: Identifiable {
        let id: Int
        let title: String
        var strong = false
        let run: () -> Void
    }

    @Published private(set) var card: OrbCard?
    @Published var keys = CardKeys()
    /// The answer whose time on screen is over. The bar still has it.
    private var faded: String?
    private var fading: DispatchWorkItem?
    /// The pointer is on the card, or a screen reader is on: the answer stays.
    var beingRead: () -> Bool = { NSWorkspace.shared.isVoiceOverEnabled }
    var later: (Double, DispatchWorkItem) -> Void = { DispatchQueue.main.asyncAfter(deadline: .now() + $0, execute: $1) }
    /// Where the step lands (Quartz global): the card goes beside it.
    private(set) var near: CGRect?
    let state: AppState
    var openBar: () -> Void = {}
    private var watch: [AnyCancellable] = []

    init(state: AppState) {
        self.state = state
        let m = state.overlay.model
        let changes: [AnyPublisher<Void, Never>] = [
            m.$confirm.map { $0?.id }.removeDuplicates().map { _ in () }.eraseToAnyPublisher(),
            state.$changedReview.map { _ in () }.eraseToAnyPublisher(), state.$failure.map { _ in () }.eraseToAnyPublisher(),
            state.$answer.map { _ in () }.eraseToAnyPublisher(), state.$answerIsProblem.map { _ in () }.eraseToAnyPublisher(),
        ]
        watch = [Publishers.MergeMany(changes).receive(on: DispatchQueue.main).sink { [weak self] in MainActor.assumeIsolated { self?.refresh() } }]
        refresh()
    }

    /// For pictures.
    init(sample: OrbCard, state: AppState) {
        self.state = state
        card = sample
    }

    static func card(_ s: AppState) -> OrbCard? {
        if let c = s.overlay.model.confirm { return .review(id: c.id, card: c.card, ends: c.start + c.total) }
        if let why = s.changedReview { return .changed(why) }
        if let f = s.failure { return .failed(f, why: s.answerIsProblem ? s.answer : nil) }
        guard let a = s.answer else { return nil }
        // Its own button, since no earlier talk is needed to go on with a job.
        if a == ReplyChoices.tookOver { return .answer(a, choices: ["Continue"]) }
        if a == ReplyChoices.ready { return .answer(a, choices: ["Go ahead"]) }
        guard !s.answerIsProblem, s.companion.memoryEnabled else { return .answer(a, choices: []) }
        let (text, choices) = ReplyChoices.of(a)  // a short reply needs the talk so far
        return .answer(text, choices: choices)
    }

    func refresh() {
        if state.answer != faded { faded = nil }
        var c = Self.card(state)
        if case .answer = c, faded != nil { c = nil }
        guard c != card else { return }
        fading?.cancel()
        if let c { fade(c) }
        near = state.overlay.model.confirm?.near
        keys = CardKeys()
        card = c
    }

    /// An answer goes once there was time to read it, like one drawn on the
    /// screen. A question waits for its reply, and a problem for the user.
    private func fade(_ c: OrbCard) {
        guard case .answer(let text, let options) = c, options.isEmpty, !text.contains("?"), !state.answerIsProblem else { return }
        let work = DispatchWorkItem { [weak self] in
            MainActor.assumeIsolated {
                guard let self, self.card == c else { return }
                if self.beingRead() { return self.fade(c) }
                self.faded = self.state.answer
                self.refresh()
            }
        }
        fading = work
        later(DrawItem.answerLife(text), work)
    }

    var choices: [Choice] {
        switch card {
        case nil: return []
        case .review(_, let c, _):
            return [Choice(id: 0, title: "Cancel") { [weak self] in self?.answer(false) },
                    Choice(id: 1, title: c.approve, strong: true) { [weak self] in self?.answer(true) }]
        case .changed:
            return [Choice(id: 0, title: "Review again", strong: true) { [weak self] in self?.state.reviewAgain() },
                    Choice(id: 1, title: "Leave it") { [weak self] in self?.close() }]
        case .failed(let e, _):
            // It may have worked: doing it all again could do it twice.
            if e == .unconfirmed || !state.canRetry {
                return [Choice(id: 0, title: "OK") { [weak self] in self?.close() },
                        Choice(id: 1, title: "Tell it what to do") { [weak self] in self?.close(); self?.openBar() }]
            }
            return [Choice(id: 0, title: "Try again", strong: true) { [weak self] in self?.state.tryAgain() },
                    Choice(id: 1, title: "Leave it") { [weak self] in self?.close() }]
        case .answer(let text, let options):
            if options.isEmpty {
                guard text.contains("?"), !state.answerIsProblem else { return [] }
                return [Choice(id: 0, title: "Reply") { [weak self] in self?.openBar() }]
            }
            return options.enumerated().map { i, o in Choice(id: i, title: o) { [weak self] in self?.state.ask(o) } }
        }
    }

    /// Whichever way a review is left without its yes, the answer is no.
    func answer(_ yes: Bool) {
        guard case .review(let id, _, _)? = card, state.overlay.model.confirm?.id == id else { return }
        state.overlay.model.answerConfirm(yes, source: NSApp?.currentEvent?.type == .keyDown ? .key : .click)
        refresh()
    }

    func close() {
        switch card {
        case nil: return
        case .review?: answer(false)
        case .changed?: state.changedReview = nil; state.failure = nil
        case .failed?: state.failure = nil; if state.answerIsProblem { state.answer = nil }
        case .answer?: state.answer = nil
        }
        refresh()
    }

    func press(_ i: Int) {
        let c = choices
        if c.indices.contains(i) { c[i].run() }
        refresh()
    }

    /// true = used up. Shortcuts with Command go on to the menu.
    func key(_ e: NSEvent) -> Bool {
        guard card != nil, !e.modifierFlags.contains(.command) else { return false }
        return key(code: e.keyCode, shift: e.modifierFlags.contains(.shift), repeated: e.isARepeat)
    }

    func key(code: UInt16, shift: Bool = false, repeated: Bool = false) -> Bool {
        let k: CardKeys.Key = switch code {
        case 48: shift ? .back : .next
        case 124, 125: .next
        case 123, 126: .back
        case 36, 49, 76: .press
        case 53: .escape
        default: .other
        }
        switch keys.handle(k, count: choices.count, repeated: repeated) {
        case .press(let i): press(i)
        case .close: close()
        case .moved, .ignored: break
        }
        return true
    }
}

struct OrbCardView: View {
    @ObservedObject var model: CardModel
    /// Fixed for pictures.
    var now: Double?

    var body: some View {
        Group {
            if let card = model.card {
                content(card)
                    .padding(16)
                    .frame(width: card.isReview ? 380 : 340, alignment: .leading)
                    .darkCard()
                    .overlay(alignment: .topTrailing) { if !card.isReview { closeButton } }
                    .accessibilityElement(children: .contain)
                    .accessibilityLabel("Freefall")
            }
        }
        .padding(22)  // room for the shadow
        .fixedSize()
    }

    private var closeButton: some View {
        Button { model.close() } label: {
            Image(systemName: "xmark").font(T.icon(9, .bold)).foregroundStyle(P.onPill2)
                .frame(width: 20, height: 20).background(Circle().fill(P.onPill.opacity(0.14))).contentShape(Circle())
        }
        .buttonStyle(.plain).padding(10)
        .voiceControl("Close", hint: "Close this card")
    }

    @ViewBuilder private func content(_ card: OrbCard) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            switch card {
            case .review(_, let c, let ends): review(c, ends: ends)
            case .changed(let why): message("It changed after your yes", why, icon: "exclamationmark.shield.fill")
            case .failed(let e, let why):
                message(e == .unconfirmed ? "Could not confirm it" : "Could not finish",
                        why ?? (e == .unconfirmed ? "It may have worked. Check the window before you try again." : "Something stopped it part way."),
                        icon: "exclamationmark.triangle.fill")
            case .answer(let text, _): words(text).padding(.trailing, 18)
            }
            buttons
        }
    }

    private func review(_ c: ReviewCard, ends: Double) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(c.title).font(T.title).foregroundStyle(P.onPill).fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            if !c.rows.isEmpty {
                ViewThatFits(in: .vertical) {
                    rows(c)
                    ScrollView(.vertical) { rows(c) }
                }
                .frame(maxHeight: 260)
            }
            if let w = c.warning {
                Label(w, systemImage: "exclamationmark.triangle.fill").font(T.callout).foregroundStyle(P.holdBright)
                    .fixedSize(horizontal: false, vertical: true)
            }
            TimelineView(.periodic(from: .now, by: 1)) { _ in
                let left = max(0, Int((ends - (now ?? BuddyModel.now)).rounded(.up)))
                Text("Cancels itself in \(left) s. It never \(c.never) by itself.").font(T.callout.monospacedDigit()).foregroundStyle(P.onPill2)
            }
        }
    }

    private func rows(_ c: ReviewCard) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            ForEach(c.rows.indices, id: \.self) { i in
                VStack(alignment: .leading, spacing: 1) {
                    Text(c.rows[i].name).font(T.caption).foregroundStyle(P.onPill2)
                    Text(c.rows[i].value).font(T.body).foregroundStyle(P.onPill).fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .combine)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func message(_ title: String, _ text: String, icon: String) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: icon).font(T.icon(14)).foregroundStyle(P.holdBright).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 3) {
                Text(title).font(T.headline).foregroundStyle(P.onPill)
                Text(text).font(T.body).foregroundStyle(P.onPill2).fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.trailing, 18)
        .accessibilityElement(children: .combine)
    }

    private func words(_ text: String) -> some View {
        let t = Text(text).font(T.body).foregroundStyle(P.onPill)
        return ViewThatFits(in: .vertical) {
            t.fixedSize(horizontal: false, vertical: true)
            ScrollView(.vertical) { t.fixedSize(horizontal: false, vertical: true) }
        }
        .frame(maxHeight: 300)
    }

    @ViewBuilder private var buttons: some View {
        let all = model.choices
        if !all.isEmpty {
            let row = ForEach(all) { c in
                Button(c.title) { model.press(c.id) }
                    .buttonStyle(CardButtonStyle(strong: c.strong, focused: model.keys.focus == c.id))
                    .voiceControl(c.title, hint: model.keys.focus == c.id ? "Chosen. Return presses it" : "Tab chooses it")
            }
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 8) { row }
                VStack(alignment: .leading, spacing: 8) { row }
            }
        }
    }
}

/// Shows the card beside what it is about, else by the orb.
@MainActor
final class CardController {
    let model: CardModel
    let panel = OrbPanel()
    private let state: AppState
    private let orbFrame: () -> CGRect
    private var watch: [AnyCancellable] = []
    private var shown: OrbCard?

    init(state: AppState, orbFrame: @escaping () -> CGRect, openBar: @escaping () -> Void) {
        self.state = state
        self.orbFrame = orbFrame
        model = CardModel(state: state)
        model.openBar = openBar
        model.beingRead = { [weak panel] in
            NSWorkspace.shared.isVoiceOverEnabled || panel.map { $0.isVisible && $0.frame.contains(NSEvent.mouseLocation) } ?? false
        }
        let host = NSHostingView(rootView: OrbCardView(model: model))
        host.sizingOptions = [.intrinsicContentSize]
        panel.contentView = host
        panel.onKey = { [weak self] e in self?.model.key(e) ?? false }
        watch = [
            NotificationCenter.default.publisher(for: NSView.frameDidChangeNotification, object: host).sink { [weak self] _ in
                MainActor.assumeIsolated { self?.place() }
            },
            model.$card.receive(on: DispatchQueue.main).sink { [weak self] _ in MainActor.assumeIsolated { self?.update() } },
        ]
    }

    /// Keys typed a moment ago were meant for another app: then the card waits
    /// for the open shortcut or a click before it takes the keyboard.
    static func takesKeyboard(isReview: Bool, sinceLastKey: Double) -> Bool { isReview && sinceLastKey > 1.5 }

    func update() {
        panel.sharingType = state.letModelSeeFreefall ? .readOnly : .none
        guard let card = model.card else {
            shown = nil
            panel.orderOut(nil)  // the keyboard goes back to the app before the step runs
            return
        }
        place()
        guard card != shown else { return }
        shown = card
        panel.orderFrontRegardless()
        if case .review(let id, _, let ends) = card {
            // No answer is a no, also when nothing on the screen is moving.
            DispatchQueue.main.asyncAfter(deadline: .now() + max(0, ends - BuddyModel.now)) { [weak self] in
                guard let m = self?.state.overlay.model, m.confirm?.id == id else { return }
                m.answerConfirm(false)
            }
            let idle = CGEventSource.secondsSinceLastEventType(.hidSystemState, eventType: .keyDown)
            if Self.takesKeyboard(isReview: true, sinceLastKey: idle) { panel.makeKeyAndOrderFront(nil) }
        }
    }

    /// The open shortcut goes to an open card's buttons first. false: there
    /// are none, or the keyboard is there already.
    func takeKeyboard() -> Bool {
        guard model.card != nil, !model.choices.isEmpty, !panel.isKeyWindow else { return false }
        panel.makeKeyAndOrderFront(nil)
        return true
    }

    func place() {
        guard model.card != nil, let size = panel.contentView?.fittingSize, let main = NSScreen.screens.first?.frame.height else { return }
        panel.setFrame(Self.frame(size: size, near: model.near, orb: orbFrame(), mainHeight: main,
                                  screens: NSScreen.screens.map(\.visibleFrame)), display: true)
    }

    /// Screen coordinates (origin bottom-left). `near`: Quartz, origin top-left.
    static func frame(size: CGSize, near: CGRect?, orb: CGRect, mainHeight: CGFloat, screens: [CGRect]) -> CGRect {
        func flip(_ r: CGRect) -> CGRect { CGRect(x: r.minX, y: mainHeight - r.maxY, width: r.width, height: r.height) }
        if let near, let s = screens.first(where: { $0.contains(CGPoint(x: near.midX, y: mainHeight - near.midY)) }) {
            return flip(OverlayGeometry.placeCard(size: size, near: near, pointer: .zero, in: flip(s), margin: 0, topInset: 0))
        }
        let s = screens.first { $0.intersects(orb) } ?? screens.first ?? orb
        let x = min(max(s.minX, orb.midX - size.width / 2), s.maxX - size.width)
        // Toward the screen's middle: above an orb in the lower half.
        let y = orb.midY < s.midY ? orb.maxY - 22 : orb.minY - size.height + 22
        return CGRect(x: x, y: max(s.minY, min(y, s.maxY - size.height)), width: size.width, height: size.height)
    }
}
