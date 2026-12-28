import Foundation

/// Read aloud (docs/read-aloud.md), like tv.html's applyRead(): the hub says which reading to
/// play (`game.read`) and the TV plays each `seq` once. Never starts one already under way when
/// the TV connects, stops when `read` goes away (the phase moved on, Stop, reading turned off),
/// and fetches the game's readings ahead of time. Same volume and on/off as the sounds.
public final class ReadPlayer {
    public enum Action: Equatable, Sendable {
        /// Fetch these ahead of time (the whole game's readings); drop any others.
        /// With `confirm`, tell the hub when they're all here.
        case prefetch([String], confirm: String? = nil)
        case play(url: String, volume: Float)
        /// The host changed the volume during a reading.
        case volume(Float)
        case stop
    }

    private let output: (Action) -> Void
    private var connected = false
    private var lastSeq: Int?
    private var prefetched: [String]?
    private var confirm: String?
    private var level: (on: Bool, volume: Int)?

    public init(output: @escaping (Action) -> Void) { self.output = output }

    /// After a disconnect: the next state is "the first after connecting" again.
    public func reset() { connected = false; confirm = nil }

    public func update(_ s: HubState) {
        let st = s.game.settings
        if s.audioURLs != prefetched || s.audioConfirm != nil && s.audioConfirm != confirm {
            prefetched = s.audioURLs
            confirm = s.audioConfirm
            output(.prefetch(s.audioURLs, confirm: s.audioConfirm))
        }
        let volume = Float(max(0, min(100, st.volume))) / 100
        defer { level = (st.soundOn, st.volume) }

        let r = s.game.read
        guard connected else {                       // just connected: don't start mid-clue
            connected = true
            lastSeq = r?.seq
            return
        }
        guard let r else {
            if lastSeq != nil { output(.stop) }
            lastSeq = nil
            return
        }
        if r.seq != lastSeq {
            lastSeq = r.seq
            output(st.soundOn ? .play(url: r.url, volume: volume * volume) : .stop)
        } else if let l = level, l.on != st.soundOn || l.volume != st.volume {
            output(st.soundOn ? .volume(volume * volume) : .stop)      // sound turned off: stop
        }
    }
}
