import AVFoundation
import BuzzardKit
import CryptoKit
import os

private let log = Logger(subsystem: "dev.buzzard.host", category: "voice")

/// This device's own voice, for games without the hub's recordings. It works offline, and makes sound
/// files ahead of time (kept in Caches), so a reading starts at once and its length is known.
@MainActor
final class DeviceVoice: LocalVoice {
    private let folder = URL.cachesDirectory.appending(path: "Voice")
    private let voice = AVSpeechSynthesisVoice(language: "en-US")
    private var synthesizer = AVSpeechSynthesizer()
    private var ready: [String: (url: URL, ms: Int)] = [:]
    private var waiting: [String] = []
    private var working: UUID?

    func find(_ text: String) -> (url: URL, ms: Int)? {
        if let r = ready[text] { return r }
        let url = file(text)
        guard let f = try? AVAudioFile(forReading: url), f.length > 0 else { return nil }
        let r = (url, Int(Double(f.length) / f.fileFormat.sampleRate * 1000))
        ready[text] = r
        return r
    }

    func make(_ texts: [String]) {
        waiting = texts.filter { find($0) == nil }
        next()
    }

    private func file(_ text: String) -> URL {
        let key = SHA256.hash(data: Data("\(voice?.identifier ?? "")|\(text)".utf8)).prefix(16).map { String(format: "%02x", $0) }.joined()
        return folder.appending(path: "\(key).caf")
    }

    private func next() {
        guard working == nil, !waiting.isEmpty else { return }
        let text = waiting.removeFirst(), job = UUID()
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let part = folder.appending(path: "\(job).part.caf"), writer = Writer(url: part)
        working = job
        let u = AVSpeechUtterance(string: text)
        u.voice = voice
        synthesizer.write(u) { @Sendable [weak self] buffer in
            // Called on a thread of its own; an empty buffer is the end.
            if writer.add(buffer) { Task { @MainActor in self?.finish(job, text, part) } }
        }
        Task { [weak self] in                       // it can fail without a word: go on without this one
            try? await Task.sleep(for: .seconds(30))
            guard let self, self.working == job else { return }
            log.error("no voice for a text of \(text.count) characters")
            self.synthesizer = AVSpeechSynthesizer()
            self.finish(job, text, part)
        }
    }

    private func finish(_ job: UUID, _ text: String, _ part: URL) {
        guard working == job else { return }
        working = nil
        let done = file(text)
        try? FileManager.default.removeItem(at: done)
        try? FileManager.default.moveItem(at: part, to: done)
        next()
    }

    private final class Writer: @unchecked Sendable {
        private let url: URL
        private var file: AVAudioFile?
        private var ended = false
        init(url: URL) { self.url = url }

        /// True once, at the end.
        func add(_ buffer: AVAudioBuffer) -> Bool {
            guard !ended else { return false }
            guard let pcm = buffer as? AVAudioPCMBuffer, pcm.frameLength > 0 else {
                ended = true
                file = nil                          // closes it
                return true
            }
            do {
                if file == nil {
                    file = try AVAudioFile(forWriting: url, settings: pcm.format.settings, commonFormat: pcm.format.commonFormat,
                                           interleaved: pcm.format.isInterleaved)
                }
                try file?.write(from: pcm)
            } catch {
                log.error("can't save the voice: \(error.localizedDescription, privacy: .public)")
            }
            return false
        }
    }
}
