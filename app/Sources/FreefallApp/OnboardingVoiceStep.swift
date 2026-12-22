import FreefallClient
import FreefallCore
import SwiftUI

/// Step 3, Voice: the talk shortcut, then speech to text. The on-device
/// models are the installer from Settings > Voice (`SpeechModels`): size,
/// installed state, the recommended default, download progress and Cancel.
/// Nothing downloads until the user picks a model, and nothing is bundled in
/// the DMG; every file is checked against its SHA-256 by the brain before it
/// counts. Continuing with no model is fine: speech then goes to the cloud,
/// or the user types instead.
extension OnboardingView {
    @ViewBuilder var voiceStep: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 10) {
                Text("Hold").font(T.title).foregroundStyle(P.ink)
                if state.companion.talk == .defaultTalk {
                    Keycap(text: "⌃ control", large: true)
                    Text("+").font(T.title).foregroundStyle(P.ink2)
                    Keycap(text: "space", large: true)
                } else {
                    Keycap(text: state.companion.talk.display, large: true)
                }
                Text("to talk, in any app.").font(T.title).foregroundStyle(P.ink)
            }
            .accessibilityElement(children: .ignore)
            .voiceLabel("Hold \(state.companion.talk.words) to talk, in any app. Change it in Settings > Shortcuts.")

            speechModelList

            SwitchRow(title: "Also speak replies", detail: "Off by default. Answers are always written on screen; this reads them out loud too.",
                     isOn: $state.voiceOn, hint: "Turns spoken replies on or off. Answers stay written on screen either way.")
            if state.voiceOn {
                HStack(spacing: 12) {
                    Segments(label: "Reply voice", options: [(SpeechSettings.Engine.system, "On this Mac"), (.openai, "OpenAI")],
                               selection: Binding(get: { state.voiceEngine }, set: { e in
                                   state.voiceEngine = e
                                   state.voiceName = ""
                               }))
                    Button { state.playTestReply() } label: {
                        Label("Play a test reply", systemImage: "speaker.wave.2.fill").labelStyle(.titleAndIcon)
                    }
                    .buttonStyle(SecondaryButton())
                    .voiceControl("Play a test reply", hint: "Speaks one sample line in the chosen voice. No microphone needed.")
                }
                Text(voiceNote).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            }
        }
        .onAppear { if !isStatic { speech.refresh() } }
    }

    var voiceNote: String {
        if state.voiceEngine == .system { return "Spoken on this Mac. Nothing leaves it." }
        return state.keyIsSaved("OPENAI_API_KEY")
            ? "Each reply's text goes to OpenAI." : "Needs an OpenAI key. Until then it speaks on this Mac."
    }

    // MARK: Speech to text

    @ViewBuilder var speechModelList: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Speech to text").font(T.headline).foregroundStyle(P.ink)
                .voiceLabel("Speech to text").accessibilityAddTraits(.isHeader)
            if !speech.available {
                Text("On-device speech needs Python 3.12 or 3.13 in this brain. You can still use the cloud, or set it up later in Settings > Voice.")
                    .font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            } else if speech.needsRuntime {
                Text("On-device speech is not part of this brain. Freefall.dmg includes it. You can still use the cloud.")
                    .font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            }
            VStack(spacing: 0) {
                ForEach(Array(LocalSpeechModel.all.enumerated()), id: \.element.id) { i, m in
                    if i > 0 { Rectangle().fill(P.hairlineStrong).frame(height: 1).padding(.leading, 14) }
                    speechRow(m)
                }
                Rectangle().fill(P.hairlineStrong).frame(height: 1).padding(.leading, 14)
                cloudRow
            }
            .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surfaceSunken))
            .overlay(RoundedRectangle(cornerRadius: Theme.Radius.card).stroke(P.hairlineStrong, lineWidth: 1))
            Text(speechNote).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
        }
    }

    var speechNote: String {
        state.speechModel.isEmpty
            ? "Nothing downloads until you pick a model. You can continue without one and pick it later in Settings > Voice."
            : "Your voice stays on this Mac, so Live mode stays off. The text of what you say still goes to your model."
    }

    func speechRow(_ m: LocalSpeechModel) -> some View {
        let s = speech.state(m.id)
        let inUse = state.speechModel == m.id && s == .ready
        return HStack(spacing: 12) {
            Image(systemName: inUse ? "checkmark.circle.fill" : "waveform")
                .font(T.title)
                .foregroundStyle(inUse ? P.accentText : P.ink2)
                .frame(width: 22).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text(m.name).font(T.headline).foregroundStyle(P.ink)
                    Text(m.isDefault ? "Recommended · \(m.size)" : m.size).font(T.callout).foregroundStyle(P.ink2)
                }
                if case .downloading(let p) = s {
                    HStack(spacing: 8) {
                        ProgressBar(value: p).frame(width: 180)
                        Text("Downloading \(Int(p * 100))%").font(T.callout.monospacedDigit()).foregroundStyle(P.ink2)
                    }
                } else if case .failed(let why) = s {
                    Text(why).font(T.callout).foregroundStyle(P.ink).fixedSize(horizontal: false, vertical: true)
                } else {
                    Text(m.note).font(T.callout).foregroundStyle(P.ink2).lineLimit(1)
                }
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 8)
            speechAction(m, s, inUse: inUse)
        }
        .padding(.horizontal, 12).padding(.vertical, 8)
        .accessibilityElement(children: .contain)
    }

    @ViewBuilder func speechAction(_ m: LocalSpeechModel, _ s: SpeechModelState, inUse: Bool) -> some View {
        switch s {
        case .checking, .unavailable:
            if speech.available && !speech.needsRuntime && !isStatic { ProgressView().controlSize(.small) }
        case .missing, .failed:
            Button(s == .missing ? "Download" : "Try again") { download(m) }
                .buttonStyle(SecondaryButton())
                .disabled(speech.working != nil || speech.needsRuntime || !speech.available)
                .voiceControl("Download \(m.name)", hint: "Downloads \(m.size) once from Hugging Face, checks every file, then keeps your voice on this Mac")
        case .downloading:
            Button("Cancel") { speech.cancel() }
                .buttonStyle(SecondaryButton())
                .voiceControl("Cancel download", hint: "Stops the \(m.name) download. Nothing half-downloaded is kept.")
        case .ready:
            if inUse {
                StatusTag(on: true, onText: "In use").voiceLabel("\(m.name): in use")
            } else {
                Button("Use") { state.speechModel = m.id }
                    .buttonStyle(SecondaryButton())
                    .voiceControl("Use \(m.name)", hint: "Already on this Mac. Turns your speech into text here.")
            }
        }
    }

    func download(_ m: LocalSpeechModel) {
        state.downloadSpeechModel(m.id, using: speech)
    }

    var cloudRow: some View {
        let on = state.speechModel.isEmpty
        return HStack(spacing: 12) {
            Image(systemName: on ? "checkmark.circle.fill" : "cloud")
                .font(T.title).foregroundStyle(on ? P.accentText : P.ink2)
                .frame(width: 22).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text("Cloud").font(T.headline).foregroundStyle(P.ink)
                Text("No download. Your voice goes with your request, to the companies you agreed to.")
                    .font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 8)
            if on {
                StatusTag(on: true, onText: "In use").voiceLabel("Cloud speech to text: in use")
            } else {
                Button("Use") { state.speechModel = "" }
                    .buttonStyle(SecondaryButton())
                    .voiceControl("Use cloud speech to text", hint: "Sends your voice with your request instead of keeping it on this Mac")
            }
        }
        .padding(.horizontal, 12).padding(.vertical, 8)
    }
}

/// A thin progress bar drawn in SwiftUI (so it also renders to PNG).
struct ProgressBar: View {
    let value: Double
    var body: some View {
        GeometryReader { g in
            ZStack(alignment: .leading) {
                Capsule().fill(P.hairlineStrong)
                Capsule().fill(P.action).frame(width: g.size.width * min(1, max(0, value)))
            }
        }
        .frame(height: 6)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Download progress")
        .accessibilityValue("\(Int(value * 100)) percent")
    }
}
