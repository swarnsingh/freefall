import AVFoundation
import Foundation
import Testing
@testable import FreefallClient

/// Spoken replies: the on-device voice renders real audio for a `say` line.
/// Rendered to buffers with AVSpeechSynthesizer.write, never played.
/// FREEFALL_REPLY_WAV=<path> also writes the audio to a WAV there, so a
/// speech-to-text check can compare it with the reply text (README: Voice that stays on your Mac).
@Suite struct SpokenReplyTests {
    static let reply = "I typed hello"

    /// Writes audio buffers without playing them. A voice that fails to
    /// report completion fails this test instead of hanging the entire suite.
    /// AVSpeechSynthesizer.write does not always send a final empty buffer
    /// (macOS 26 ends with a 1-frame buffer), so the end of the render is the
    /// delegate's didFinish, or an empty buffer where the OS still sends one.
    final class Finisher: NSObject, AVSpeechSynthesizerDelegate {
        let onEnd: () -> Void
        init(_ onEnd: @escaping () -> Void) { self.onEnd = onEnd }
        func speechSynthesizer(_ s: AVSpeechSynthesizer, didFinish u: AVSpeechUtterance) { onEnd() }
        func speechSynthesizer(_ s: AVSpeechSynthesizer, didCancel u: AVSpeechUtterance) { onEnd() }
    }

    @MainActor
    static func render(_ u: AVSpeechUtterance, to path: String?) async -> (frames: Int, rate: Double, peak: Float)? {
        typealias Rendered = (frames: Int, rate: Double, peak: Float)
        let synth = AVSpeechSynthesizer()
        var finisherKeeper: Finisher?
        let rendered = await withCheckedContinuation { (done: CheckedContinuation<Rendered?, Never>) in
            let lock = NSLock()
            var finished = false
            var frames = 0, rate = 0.0
            var peak: Float = 0
            var file: AVAudioFile?
            let deadline = DispatchWorkItem {
                lock.lock()
                defer { lock.unlock() }
                guard !finished else { return }
                finished = true
                done.resume(returning: nil)
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 8, execute: deadline)
            let finisher = Finisher {
                lock.lock()
                defer { lock.unlock() }
                guard !finished else { return }
                finished = true
                deadline.cancel()
                done.resume(returning: (frames, rate, peak))
            }
            synth.delegate = finisher
            finisherKeeper = finisher
            synth.write(u) { buffer in
                lock.lock()
                defer { lock.unlock() }
                guard !finished else { return }
                guard let pcm = buffer as? AVAudioPCMBuffer, pcm.frameLength > 0 else {
                    finished = true  // an empty buffer marks the end
                    deadline.cancel()
                    done.resume(returning: (frames, rate, peak))
                    return
                }
                frames += Int(pcm.frameLength)
                rate = pcm.format.sampleRate
                if let ch = pcm.floatChannelData?[0] {
                    for i in 0..<Int(pcm.frameLength) { peak = max(peak, abs(ch[i])) }
                } else if let ch = pcm.int16ChannelData?[0] {
                    for i in 0..<Int(pcm.frameLength) { peak = max(peak, abs(Float(ch[i]) / 32768)) }
                }
                if let path {
                    if file == nil {
                        file = try? AVAudioFile(forWriting: URL(fileURLWithPath: path), settings: pcm.format.settings,
                                                commonFormat: pcm.format.commonFormat, interleaved: pcm.format.isInterleaved)
                    }
                    try? file?.write(from: pcm)
                }
            }
        }
        // Keep the synthesizer alive while suspended waiting for its callback.
        if rendered == nil { synth.stopSpeaking(at: .immediate) }
        withExtendedLifetime((synth, finisherKeeper)) {}
        return rendered
    }

    @Test func onDeviceVoiceRendersTheReply() async throws {
        let speech = SystemSpeech()
        #expect(speech.utterance("   ") == nil)  // a blank line is never spoken
        let u = try #require(speech.utterance("  \(Self.reply)\n"))
        #expect(u.speechString == Self.reply)
        let out = ProcessInfo.processInfo.environment["FREEFALL_REPLY_WAV"]
        let r = try #require(await Self.render(u, to: out), "the on-device render did not finish within 8 seconds")
        #expect(r.rate > 0)
        let seconds = Double(r.frames) / r.rate
        // Three words at normal speed: well under a second is silence or a
        // stub, several seconds a stuck voice.
        #expect(seconds > 0.4 && seconds < 5, "rendered \(seconds) s")
        #expect(r.peak > 0.05, "peak \(r.peak): the audio is not silent")
    }
}
