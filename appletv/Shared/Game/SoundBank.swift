import AVFoundation
import BuzzardKit
import os

private let log = Logger(subsystem: "dev.buzzard.tv", category: "sound")

/// Plays BuzzardKit's synthesized sounds. Every sound is rendered once, in the background when
/// its theme first shows, so a buzz plays with no delay. The `.ambient` session mixes with (and doesn't stop)
/// anything else playing.
final class SoundBank: @unchecked Sendable {
    static let shared = SoundBank()

    private let engine = AVAudioEngine()
    private let format = AVAudioFormat(standardFormatWithSampleRate: Synth.rate, channels: 1)!
    private var players: [AVAudioPlayerNode] = []
    private var next = 0
    private var buffers: [String: AVAudioPCMBuffer] = [:]
    private let lock = NSLock()
    private let queue = DispatchQueue(label: "buzzard.sound")

    private init() {
        #if os(iOS)
        // The game's voice and sounds play even with the ring switch on silent.
        try? AVAudioSession.sharedInstance().setCategory(.playback, options: .mixWithOthers)
        #else
        try? AVAudioSession.sharedInstance().setCategory(.ambient)
        #endif
        try? AVAudioSession.sharedInstance().setActive(true)
        // A few voices, so sounds can overlap (a buzz over the end of "open").
        for _ in 0..<4 {
            let p = AVAudioPlayerNode()
            engine.attach(p)
            engine.connect(p, to: engine.mainMixerNode, format: format)
            players.append(p)
        }
        try? engine.start()
        prepare("classic")                          // the volume chime, whatever the theme
    }

    private var prepared: Set<String> = []          // on `queue`

    /// Renders a theme's sounds ahead of time (well under a second, off the main thread). Call it
    /// with the hub's theme; again for the same one does nothing.
    func prepare(_ theme: String) {
        queue.async {
            guard self.prepared.insert(theme).inserted else { return }
            for type in Sounds.types {
                for player in Sounds.perPlayer.contains(type) ? ["R", "G", "B", "Y"] : [nil] {
                    _ = self.buffer(type, player, theme)
                }
            }
        }
    }

    private func buffer(_ type: String, _ player: String?, _ theme: String) -> AVAudioPCMBuffer? {
        let p = Sounds.perPlayer.contains(type) ? (player ?? "") : ""
        let key = "\(theme)|\(type)|\(p)"
        lock.lock()
        if let b = buffers[key] { lock.unlock(); return b }
        lock.unlock()
        guard let samples = Sounds.render(type, player: player, theme: theme), let b = pcm(samples) else { return nil }
        lock.lock(); buffers[key] = b; lock.unlock()
        return b
    }

    private func pcm(_ samples: [Float]) -> AVAudioPCMBuffer? {
        guard let b = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(samples.count)) else { return nil }
        b.frameLength = b.frameCapacity
        samples.withUnsafeBufferPointer { b.floatChannelData![0].update(from: $0.baseAddress!, count: samples.count) }
        return b
    }

    func play(_ p: EventPlayer.Play) {
        queue.async {
            guard let b = self.buffer(p.type, p.player, p.theme) else { return }
            log.info("play \(p.theme, privacy: .public) \(p.type, privacy: .public) \(p.player ?? "-", privacy: .public) at \(p.volume)")
            DispatchQueue.main.async { self.start(b, volume: p.volume) }
        }
    }

    /// Main thread.
    @discardableResult
    private func start(_ b: AVAudioPCMBuffer, volume: Float) -> AVAudioPlayerNode {
        if !engine.isRunning { try? engine.start() }
        let node = players[next]
        next = (next + 1) % players.count
        node.stop()
        node.volume = volume
        node.scheduleBuffer(b, at: nil)
        node.play()
        return node
    }

    /// Plays the startup intro's music now (`Sounds.intro`, already rendered) and returns what stops it.
    @MainActor
    func playIntro(_ samples: [Float], volume: Float) -> () -> Void {
        guard let b = pcm(samples) else { return {} }
        let node = start(b, volume: volume)
        return { node.stop() }
    }
}
