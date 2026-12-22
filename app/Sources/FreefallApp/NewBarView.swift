import Combine
import FreefallClient
import FreefallCore
import SwiftUI

/// Drives the new bar: turns what AppState and the overlay already publish
/// (listening, the active task, a pending question) into `BarEvent`s, and lets
/// `BarState.reduce` decide what is shown. The look follows
/// docs/mockups/new-bar.html.
@MainActor
final class NewBarModel: ObservableObject {
    @Published private(set) var bar: BarState = .resting
    @Published var reply = ""
    @Published private(set) var hint: String?
    private var cancellables: [AnyCancellable] = []
    private var idleTimer: Timer?
    private let state: AppState

    init(state: AppState) {
        self.state = state
        cancellables = [
            state.$listening.removeDuplicates().sink { [weak self] on in
                Task { @MainActor in self?.listeningChanged(on) }
            },
            state.$tasks.sink { [weak self] _ in
                Task { @MainActor in self?.tasksChanged() }
            },
            state.overlay.model.$confirm.sink { [weak self] c in
                Task { @MainActor in self?.confirmChanged(c) }
            },
        ]
    }

    func send(_ event: BarEvent) {
        let next = BarState.reduce(bar, event)
        guard next != bar else { return }
        bar = next
        hint = nil
        idleTimer?.invalidate()
        switch next {
        case .answered, .error:
            idleTimer = Timer.scheduledTimer(withTimeInterval: BarState.resultSeconds, repeats: false) { [weak self] _ in
                Task { @MainActor in self?.send(.idle) }
            }
        default: break
        }
    }

    private var isWorking: Bool { if case .working = bar { return true }; return false }

    private func listeningChanged(_ on: Bool) {
        if on { send(.micOrWake) } else if bar == .listening { send(.escape) }
    }

    private func tasksChanged() {
        if let t = state.current {
            if case .working = bar { return }
            if case .awaitingAnswer = bar { return }
            send(.submit(taskID: t.id))
            return
        }
        guard case .working(let id) = bar, let t = state.tasks.first(where: { $0.id == id }) else { return }
        if t.landed {
            let how = t.notes.contains { $0.hasPrefix("Using skill") } ? "skill" : "planner"
            // The task's own result line, never its title and never another task's answer.
            send(.done(BarSummary(text: BarSummary.resultText(notes: t.notes), how: how, seconds: t.duration)))
        } else if t.state == "stopped" {
            send(.stop)
        } else {
            let why = BarSummary.resultText(notes: t.notes)
            send(.failed(why.isEmpty ? "The task did not finish, and the brain gave no reason." : why))
        }
    }

    private func confirmChanged(_ c: BuddyModel.Confirm?) {
        if let c {
            guard let taskID = state.current?.id else { return }  // a question always belongs to a running task
            if !isWorking { send(.submit(taskID: taskID)) }
            send(.ask(BarPrompt(id: c.id, text: c.summary, seconds: Int(c.total), taskID: taskID)))
        } else if case .awaitingAnswer = bar {
            send(.answer)
        }
    }

    /// Return in the field: sends a request, or answers the open question.
    func submit() {
        let text = reply.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        if case .awaitingAnswer = bar {
            switch BarAnswer.read(text) {
            case .yes: state.overlay.model.answerConfirm(true, source: .key); reply = ""
            case .no: state.overlay.model.answerConfirm(false); reply = ""
            case .unclear: hint = "Waiting for a yes or a no."
            }
            return
        }
        state.ask(text)
        reply = ""
    }

    func stop() {
        state.stop()
        send(.stop)
    }
}

struct NewBarView: View {
    @ObservedObject var state: AppState
    @StateObject private var model: NewBarModel
    @FocusState private var focused: Bool

    init(state: AppState) {
        self.state = state
        _model = StateObject(wrappedValue: NewBarModel(state: state))
    }

    var body: some View {
        VStack(spacing: 10) {
            switch model.bar {
            case .resting: pill
            case .composing: composing
            case .listening: listening
            case .working(let id): working(id)
            case .awaitingAnswer(let p): asking(p)
            case .answered(let s): answered(s)
            case .error(let m): failed(m)
            }
        }
        .padding(12)
        .frame(width: 440)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.pill))
        .environment(\.colorScheme, .dark)
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Freefall bar")
    }

    private var chips: some View {
        HStack(spacing: 6) {
            chip(state.model.isEmpty ? "Model" : state.model, dot: nil)
            chip("Safety", dot: P.landed)
            Spacer(minLength: 0)
        }
    }

    private func chip(_ text: String, dot: Color?) -> some View {
        HStack(spacing: 5) {
            if let dot { Circle().fill(dot).frame(width: 7, height: 7) }
            Text(text).font(T.caption).lineLimit(1)
        }
        .padding(.horizontal, 10).padding(.vertical, 4)
        .background(Capsule().fill(P.onPill.opacity(0.1)))
        .foregroundStyle(P.onPill)
    }

    private var pill: some View {
        Button { model.send(.clickPill) } label: {
            HStack(spacing: 8) {
                Circle().fill(P.canopy).frame(width: 9, height: 9)
                Text("Control computer").font(T.body).foregroundStyle(P.onPill)
            }
            .frame(maxWidth: .infinity)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Open the Freefall bar")
    }

    private var field: some View {
        HStack(spacing: 8) {
            TextField("Ask anything", text: $model.reply)
                .textFieldStyle(.plain).font(T.body).foregroundStyle(P.onPill)
                .focused($focused)
                .onSubmit { model.submit() }
                .onAppear { focused = true }
            Button { state.startListening() } label: { Image(systemName: "mic.fill") }
                .buttonStyle(.plain).accessibilityLabel("Talk")
            Button { model.submit() } label: {
                Image(systemName: "arrow.up.circle.fill").font(T.icon(22, .regular)).foregroundStyle(P.canopy)
            }
            .buttonStyle(.plain).accessibilityLabel("Send")
        }
    }

    private var composing: some View {
        VStack(spacing: 10) {
            field
            HStack { chips; Text("Return to send").font(T.caption).foregroundStyle(P.onPill2) }
        }
        .onExitCommand { model.send(.escape) }
    }

    private var listening: some View {
        VStack(spacing: 10) {
            HStack {
                Image(systemName: "waveform").foregroundStyle(P.canopy)
                Text(state.draft.isEmpty ? "Listening…" : "\u{201C}\(state.draft)\u{201D}")
                    .font(T.body).foregroundStyle(P.onPill).lineLimit(2)
                Spacer(minLength: 0)
                Button { state.stopListening() } label: {
                    Image(systemName: "stop.circle.fill").font(T.icon(22, .regular)).foregroundStyle(P.cutaway)
                }
                .buttonStyle(.plain).accessibilityLabel("Stop listening")
            }
            HStack { chips; Text("It sends when you stop talking").font(T.caption).foregroundStyle(P.onPill2) }
        }
        .onExitCommand { state.stopListening(); model.send(.escape) }
    }

    private func working(_ id: String) -> some View {
        let t = state.tasks.first { $0.id == id } ?? state.current
        let usingSkill = t?.notes.first { $0.hasPrefix("Using skill") }
        return VStack(spacing: 10) {
            HStack(spacing: 8) {
                Text(t?.title ?? "Working").font(T.headline).foregroundStyle(P.onPill).lineLimit(1)
                if let usingSkill {
                    Text(usingSkill.replacingOccurrences(of: "Using skill", with: "skill:"))
                        .font(T.caption).foregroundStyle(P.landed)
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background(RoundedRectangle(cornerRadius: Theme.Radius.small).fill(P.landed.opacity(0.18)))
                }
                Spacer(minLength: 0)
                if let t { Text(String(format: "%.1f s", t.duration)).font(T.caption).foregroundStyle(P.onPill2) }
                Button { model.stop() } label: {
                    Image(systemName: "stop.circle.fill").font(T.icon(22, .regular)).foregroundStyle(P.cutaway)
                }
                .buttonStyle(.plain).accessibilityLabel("Stop")
            }
            if let step = t?.steps.last(where: { $0.status == .active || $0.status == .waiting }) ?? t?.steps.last {
                HStack { Text(step.text).font(T.callout).foregroundStyle(P.onPill2).lineLimit(1); Spacer(minLength: 0) }
            }
        }
    }

    private func asking(_ p: BarPrompt) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(p.text).font(T.headline).foregroundStyle(P.onPill).fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 8) {
                Image(systemName: "mic.fill").foregroundStyle(P.canopy)
                TextField("Say or type yes or no", text: $model.reply)
                    .textFieldStyle(.plain).font(T.body).foregroundStyle(P.onPill)
                    .focused($focused)
                    .onSubmit { model.submit() }
                    .onAppear { focused = true }
                // Last resort only: the words above are the main way.
                Button("Yes") { state.overlay.model.answerConfirm(true, source: .click) }.buttonStyle(.plain)
                    .font(T.caption).padding(.horizontal, 8).padding(.vertical, 3)
                    .overlay(RoundedRectangle(cornerRadius: Theme.Radius.small).stroke(P.onPill.opacity(0.25), style: StrokeStyle(lineWidth: 1, dash: [3])))
                Button("No") { state.overlay.model.answerConfirm(false) }.buttonStyle(.plain)
                    .font(T.caption).padding(.horizontal, 8).padding(.vertical, 3)
                    .overlay(RoundedRectangle(cornerRadius: Theme.Radius.small).stroke(P.onPill.opacity(0.25), style: StrokeStyle(lineWidth: 1, dash: [3])))
            }
            if let hint = model.hint { Text(hint).font(T.caption).foregroundStyle(P.hold) }
            Text("No answer in \(p.seconds) s counts as no").font(T.caption).foregroundStyle(P.onPill2)
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.onPill.opacity(0.07)))
    }

    private func answered(_ s: BarSummary) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Text(s.how == "stopped" ? "Stopped" : "Done").font(T.headline).foregroundStyle(s.how == "stopped" ? P.hold : P.landed)
                if s.how != "stopped" && !s.text.isEmpty { Text(s.text).font(T.body).foregroundStyle(P.onPill).lineLimit(2) }
                Spacer(minLength: 0)
                if s.how != "stopped" { Text(String(format: "%.1f s · %@", s.seconds, s.how)).font(T.caption).foregroundStyle(P.onPill2) }
            }
            HStack { Spacer(); Button("New request") { model.send(.clickPill) }.buttonStyle(LinkButton()) }
        }
    }

    private func failed(_ message: String) -> some View {
        HStack(spacing: 8) {
            Text("Stopped").font(T.headline).foregroundStyle(P.cutaway)
            Text(message).font(T.body).foregroundStyle(P.onPill).lineLimit(2)
            Spacer(minLength: 0)
            Button("Try again") { model.send(.clickPill) }.buttonStyle(LinkButton())
        }
    }
}
