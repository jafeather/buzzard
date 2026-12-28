import AVFoundation
import BuzzardKit
import Observation
import os

private let log = Logger(subsystem: "dev.buzzard.tv", category: "read")

/// Plays the hub's clue readings (MP3 or WAV from /tts/…, or a file kept on this device), as ReadPlayer decides. The game's
/// readings are fetched ahead of time and kept in memory (about 25 KB each), so a reading starts
/// the moment its clue opens. `speaking` drives the speaker icon.
@MainActor @Observable
final class ReadingAudio: NSObject, AVAudioPlayerDelegate {
    private(set) var speaking = false
    /// The hub asked how many of the game's readings are here: its token, and the number.
    @ObservationIgnored var onFetched: ((String, Int) -> Void)?

    @ObservationIgnored private var cache: [String: Data] = [:]
    @ObservationIgnored private var loading: [String: Task<Void, Never>] = [:]
    @ObservationIgnored private var player: AVAudioPlayer?
    @ObservationIgnored private var token = 0

    func handle(_ action: ReadPlayer.Action, base: URL) {
        switch action {
        case let .prefetch(urls, confirm):
            let want = Set(urls)
            cache = cache.filter { want.contains($0.key) }
            for u in want where cache[u] == nil && loading[u] == nil {
                loading[u] = Task {
                    if let d = await Self.fetch(u, base) { cache[u] = d }
                    loading[u] = nil
                }
            }
            guard let confirm else { return }
            let tasks = want.compactMap { loading[$0] }
            Task {
                for t in tasks { await t.value }
                onFetched?(confirm, want.filter { cache[$0] != nil }.count)
            }
        case let .play(url, volume):
            stop()
            token += 1
            let mine = token
            Task {
                var data = cache[url]
                if data == nil { data = await Self.fetch(url, base); cache[url] = data }
                guard mine == token, let data, let p = try? AVAudioPlayer(data: data) else {
                    if mine == token { log.error("can't play \(url, privacy: .public)") }
                    return
                }
                log.info("reading \(url, privacy: .public), \(p.duration) s at \(volume)")
                p.volume = volume
                p.delegate = self
                p.play()
                player = p
                speaking = true
            }
        case .volume(let v):
            player?.volume = v
        case .stop:
            stop()
        }
    }

    func stop() {
        token += 1
        player?.stop()
        player = nil
        speaking = false
    }

    nonisolated func audioPlayerDidFinishPlaying(_ p: AVAudioPlayer, successfully: Bool) {
        Task { @MainActor in
            if p === self.player { self.player = nil; self.speaking = false }
        }
    }

    private static func fetch(_ path: String, _ base: URL) async -> Data? {
        guard let url = URL(string: path, relativeTo: base)?.absoluteURL else { return nil }
        if url.isFileURL { return try? Data(contentsOf: url) }             // playing without a hub
        guard let (data, resp) = try? await URLSession.shared.data(from: url),
              (resp as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return data                        // the files never change: URLCache keeps them too
    }
}
