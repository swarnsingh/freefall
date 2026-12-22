import Foundation
import FreefallClient
import FreefallCore
import Testing
@testable import FreefallApp

/// A request made while Freefall.app lacks a grant is not queued or sent: the
/// answer card names the missing grant, and the status for `freefall-client doctor` is
/// recorded either way.
private final class CountingMic: MicrophoneStreaming {
    var onChunk: ((Data) -> Void)?
    var onLevel: ((Double) -> Void)?
    var deviceID: UInt32?
    private(set) var starts = 0
    func start() throws { starts += 1 }
    func stop() {}
}

@MainActor
private func readinessState(_ p: InputReadiness.Permissions, mic: CountingMic = CountingMic())
    -> (AppState, () -> [InputReadiness.Status]) {
    KeychainStore.service = "ai.freefall.input-readiness-tests"
    let suite = "ai.freefall.app.input-readiness-tests"
    let store = UserDefaults(suiteName: suite)!
    store.removePersistentDomain(forName: suite)
    let s = AppState(store: store, mic: mic)
    s.keyIsSaved = { _ in false }
    s.provider = "OpenAI"
    s.model = "gpt-6-luna"
    s.captureMode = .screen
    s.consent = Disclosure.Consent(accepted: Set(s.recipients(includeLive: true)))
    s.startAudioWatch = { _ in { } }
    s.readPermissions = { p }
    var recorded: [InputReadiness.Status] = []
    s.recordReadiness = { recorded.append($0) }
    s.session = ClientSession(config: SessionConfig())
    s.status = .connected
    return (s, { recorded })
}

@MainActor @Test func typedRequestWithoutScreenRecordingIsNotSentAndSaysWhatToTurnOn() {
    let (s, recorded) = readinessState(.init(screenRecording: false, accessibility: true, microphone: .allowed))
    s.draft = "open the Downloads folder"
    s.ask("open the Downloads folder")
    #expect(s.pendingText.isEmpty)
    #expect(s.answerIsProblem)
    #expect(s.answer?.contains("Screen Recording is off for Freefall") == true)
    #expect(s.draft == "open the Downloads folder", "the request can be sent again once it is fixed")
    let status = recorded().last
    #expect(status?.problems == ["screen-recording", "model-key"])
    #expect(status?.provider == "OpenAI")
}

/// The preflight said no, but this session's capture delivered a frame a
/// moment ago: Screen Recording works, so the request goes out.
@MainActor @Test func aPreflightFalseNegativeDoesNotStopARequestWhileFramesArrive() {
    let (s, recorded) = readinessState(.init(screenRecording: false, accessibility: true, microphone: .allowed))
    s.session?.noteScreenFrame()
    s.draft = "scroll down"
    s.ask("scroll down")
    #expect(!s.answerIsProblem)
    #expect(s.answer == nil)
    #expect(s.draft.isEmpty, "sent at once")
    let status = recorded().last
    #expect(status?.screenRecording == false)
    #expect(status?.screenFramesSeen == true)
    #expect(status?.problems == ["model-key"])
}

@MainActor @Test func anOldFrameIsNoProofOfScreenRecording() {
    let (s, _) = readinessState(.init(screenRecording: false, accessibility: true, microphone: .allowed))
    s.session?.noteScreenFrame(at: Date().addingTimeInterval(-60))
    s.ask("scroll down")
    #expect(s.pendingText.isEmpty)
    #expect(s.answer?.contains("Screen Recording is off for Freefall") == true)
}

@MainActor @Test func typedRequestWithoutAccessibilityIsNotSent() {
    let (s, _) = readinessState(.init(screenRecording: true, accessibility: false, microphone: .denied))
    s.ask("scroll down")
    #expect(s.pendingText.isEmpty)
    #expect(s.answer?.contains("is off for Freefall, so no screen is sent") == true)
}

@MainActor @Test func talkShortcutWithTheMicrophoneOffDoesNotShowListening() {
    let mic = CountingMic()
    let (s, recorded) = readinessState(.init(screenRecording: true, accessibility: true, microphone: .denied), mic: mic)
    s.startListening()
    #expect(mic.starts == 0)
    #expect(!s.listening)
    #expect(s.answer?.contains("the microphone is off for Freefall") == true)
    #expect(recorded().last?.microphone == .denied)
}

@MainActor @Test func typingStillWorksWithTheMicrophoneOff() {
    let (s, _) = readinessState(.init(screenRecording: true, accessibility: true, microphone: .denied))
    s.draft = "scroll down"
    s.ask("scroll down")  // the session is up: sent at once
    #expect(s.draft.isEmpty)
    #expect(!s.answerIsProblem)
    #expect(s.answer == nil)
}

@MainActor @Test func selfTestSessionsAreNeverStopped() {
    let (s, recorded) = readinessState(.init(screenRecording: false, accessibility: false, microphone: .denied))
    s.quietSessions = true
    #expect(s.checkReadiness(for: .typed) == nil)
    #expect(recorded().count == 1)
}

/// The brain answers a plain question in words without the screen, so it goes
/// out with both grants off. A request to do something does not, however it is put.
@MainActor @Test func aPlainQuestionIsSentWithoutTheScreenButARequestToActIsNot() {
    let (s, _) = readinessState(.init(screenRecording: false, accessibility: false, microphone: .denied))
    s.draft = "What is the capital of Japan?"
    s.ask("What is the capital of Japan?")
    #expect(s.draft.isEmpty, "sent at once")
    #expect(!s.answerIsProblem)

    s.ask("Can you close this tab?")
    #expect(s.answerIsProblem)

    let (r, _) = readinessState(.init(screenRecording: false, accessibility: false, microphone: .denied))
    r.ask("What is the capital of Japan?", replay: true)
    #expect(r.answerIsProblem, "a replayed title may be the model's own words")
}

@Test(arguments: ["What is 8 times 8?", "Can you respond? Are you listening to me or not?", "Hey Freefall, can you hear me",
                  "who\u{2019}s the president of France", "tell me a joke", "How do I make tea"])
func theseArePlainQuestions(text: String) { #expect(InputReadiness.isPlainQuestion(text)) }

@Test(arguments: ["Can you close the current tab of Google Chrome?", "could you please open Notes", "open the Downloads folder",
                  "will you send it?", "tell Sam I am late", "search Google for hotels?", "please scroll down", "", "hey"])
func theseAreNot(text: String) { #expect(!InputReadiness.isPlainQuestion(text)) }

/// The orb's bar: a request that is refused for a missing permission keeps
/// its words, so Return can be pressed again once that is fixed.
@MainActor @Test func theBarKeepsItsWordsWhenTheRequestIsRefused() {
    let (s, _) = readinessState(.init(screenRecording: false, accessibility: true, microphone: .allowed))
    let bar = OrbModel(state: s)
    bar.open()
    bar.draft = "scroll down"
    bar.submit()
    #expect(bar.draft == "scroll down" && bar.barOpen && bar.hint != nil)
    s.session?.noteScreenFrame()
    bar.submit()
    #expect(bar.draft.isEmpty && !bar.barOpen)
}
