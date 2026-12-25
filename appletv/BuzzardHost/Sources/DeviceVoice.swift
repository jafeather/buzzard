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
    private var listener: Listener?                 // the synthesizer doesn't keep it

    /// Clears away what was being written when the app was closed.
    init() {
        for name in (try? FileManager.default.contentsOfDirectory(atPath: folder.path)) ?? [] where name.hasSuffix(".part.caf") {
            try? FileManager.default.removeItem(at: folder.appending(path: name))
        }
    }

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

    private func next(again: Bool = false) {
        while let t = waiting.first, find(t) != nil { waiting.removeFirst() }
        guard working == nil, let text = waiting.first else { return }
        let job = UUID()
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let writer = Writer(url: folder.appending(path: "\(job).part.caf"))
        working = job
        let u = AVSpeechUtterance(string: text)
        u.voice = voice
        listener = Listener { writer.said() }
        synthesizer.delegate = listener
        synthesizer.write(u) { @Sendable [weak self] buffer in
            // Called on a thread of its own; an empty buffer is the end.
            if writer.add(buffer) { Task { @MainActor in self?.finish(job, text, writer) } }
        }
        Task { [weak self] in await self?.watch(job, text, writer, again) }
    }

    /// Some devices never send the empty buffer (seen on iPadOS 26), and now and then nothing comes at
    /// all. When it goes quiet: keep what sounds complete, else try once more, else go on without it.
    private func watch(_ job: UUID, _ text: String, _ writer: Writer, _ again: Bool) async {
        while working == job {
            try? await Task.sleep(for: .seconds(0.25))
            guard working == job else { return }
            let (seconds, quiet, said) = writer.progress
            guard quiet > (seconds == 0 ? 5 : said ? 0.2 : 1) else { continue }
            synthesizer = AVSpeechSynthesizer()             // whatever it was doing
            if seconds > 0.04 * Double(text.count) { return finish(job, text, writer) }
            log.error("the voice stopped after \(seconds) s of a text of \(text.count) characters")
            writer.discard()
            working = nil
            if again, waiting.first == text { waiting.removeFirst() }
            return next(again: !again)
        }
    }

    private func finish(_ job: UUID, _ text: String, _ writer: Writer) {
        guard working == job else { return }
        working = nil
        writer.close()
        let done = file(text)
        try? FileManager.default.removeItem(at: done)
        try? FileManager.default.moveItem(at: writer.url, to: done)
        if waiting.first == text { waiting.removeFirst() }      // also when it couldn't be saved
        next()
    }

    private final class Listener: NSObject, AVSpeechSynthesizerDelegate {
        let done: @Sendable () -> Void
        init(done: @escaping @Sendable () -> Void) { self.done = done }
        func speechSynthesizer(_ s: AVSpeechSynthesizer, didFinish u: AVSpeechUtterance) { done() }
    }

    /// Puts the sound in a file as it comes, on the synthesizer's thread.
    private final class Writer: @unchecked Sendable {
        let url: URL
        private let lock = NSLock()
        private var file: AVAudioFile?
        private var seconds = 0.0
        private var last = Date()
        private var ended = false
        private var spoken = false
        init(url: URL) { self.url = url }

        /// Seconds of sound so far, and since the last of it came.
        var progress: (seconds: Double, quiet: Double, said: Bool) { lock.withLock { (seconds, -last.timeIntervalSinceNow, spoken) } }

        /// The synthesizer says it's done; the last of the sound can still be on its way.
        func said() { lock.withLock { spoken = true } }

        /// True once, at the end.
        func add(_ buffer: AVAudioBuffer) -> Bool {
            lock.withLock {
                guard !ended else { return false }
                last = Date()
                guard let pcm = buffer as? AVAudioPCMBuffer, pcm.frameLength > 0 else {
                    ended = seconds > 0
                    return ended
                }
                do {
                    if file == nil {
                        file = try AVAudioFile(forWriting: url, settings: pcm.format.settings, commonFormat: pcm.format.commonFormat,
                                               interleaved: pcm.format.isInterleaved)
                    }
                    try file?.write(from: pcm)
                    seconds += Double(pcm.frameLength) / pcm.format.sampleRate
                } catch {
                    log.error("can't save the voice: \(error.localizedDescription, privacy: .public)")
                }
                return false
            }
        }

        func close() { lock.withLock { ended = true; file = nil } }

        func discard() {
            close()
            try? FileManager.default.removeItem(at: url)
        }
    }
}
