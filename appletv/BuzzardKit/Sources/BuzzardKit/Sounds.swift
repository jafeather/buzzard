import Foundation

/// The sound for each `event.type`, as in static/sounds.js, plus each theme's replacements
/// (from themes/<id>/effects.js: Christmas's sleigh bells, New Year's horns and fireworks).
public enum Sounds {
    /// Every event type that has a sound in some theme.
    public static let types: [String] = ["open", "joined", "left", "buzz", "correct", "wrong", "timeout", "early",
                               "daily_double", "final", "done", "start", "test_count", "test_go"] + ladder.keys.sorted()
    /// The types whose sound depends on the player (their own pitch).
    public static let perPlayer: Set<String> = ["joined", "left", "buzz", "select"]
    static let pitch: [String: Double] = ["R": 659, "G": 784, "B": 880, "Y": 988]

    typealias Make = (inout Synth, Double) -> Void          // the player's pitch

    /// The sound for an event, or nil when it has none (play nothing). Unknown themes use the
    /// defaults.
    public static func render(_ type: String, player: String? = nil, theme: String? = nil) -> [Float]? {
        if let season = Season.all[theme ?? ""] {
            var s = Synth()
            if season.make(type, pitch[player ?? ""] ?? 784, on: &s) { return s.output }
        }
        guard let make = themed[theme ?? ""]?[type] ?? classic[type] ?? ladder[type] else { return nil }
        var s = Synth()
        make(&s, pitch[player ?? ""] ?? 784)
        return s.output
    }

    /// Each theme's replacements for the classic sounds.
    private static let themed = ["christmas": christmas, "newyear": newyear]

    static let classic: [String: Make] = [
        // The buzzer test's countdown (not events from the hub: BuzzTestView plays them).
        "test_count": { s, _ in s.tone(660, 0, 0.12, .triangle, gain: 0.25) },
        "test_go": { s, _ in s.tone(1320, 0, 0.35, .triangle, gain: 0.3) },
        "open": { s, _ in s.tone(1320, 0, 0.08, .triangle, gain: 0.12) },
        "left": { s, f in s.tone(f * 2, 0, 0.1, .triangle, gain: 0.14); s.tone(f, 0.09, 0.2, .triangle, gain: 0.14) },
        "joined": { s, f in s.tone(f, 0, 0.1, .triangle, gain: 0.18); s.tone(f * 2, 0.09, 0.22, .triangle, gain: 0.18) },
        "buzz": buzz,
        "correct": { s, _ in for (i, f) in ([523, 659, 784, 1047] as [Double]).enumerated() { s.tone(f, Double(i) * 0.08, 0.3, .triangle) } },
        "wrong": { s, _ in s.tone(220, 0, 0.25, .sawtooth, gain: 0.12); s.tone(165, 0.22, 0.45, .sawtooth, gain: 0.12) },
        "timeout": { s, _ in for (i, f) in ([880, 740, 587] as [Double]).enumerated() { s.tone(f, Double(i) * 0.18, 0.14, .square, gain: 0.1) } },
        "early": { s, _ in s.tone(180, 0, 0.12, .square, gain: 0.1) },
        "daily_double": { s, _ in
            s.tone(300, 0, 0.6, .sawtooth, gain: 0.08, slideTo: 1200)
            for (i, f) in ([1568, 2093, 2637] as [Double]).enumerated() { s.tone(f, 0.55 + Double(i) * 0.07, 0.25) }
        },
        "final": { s, _ in for (i, f) in ([392, 523, 659] as [Double]).enumerated() { s.tone(f, Double(i) * 0.35, 0.6, .triangle, gain: 0.2) } },
        "done": { s, _ in
            for (i, f) in ([523, 659, 784, 659, 784, 1047] as [Double]).enumerated() { s.tone(f, Double(i) * 0.12, i == 5 ? 0.8 : 0.2, .triangle) }
        },
    ]

    static let buzz: Make = { s, f in s.tone(f, 0, 0.12, .square, gain: 0.12); s.tone(f * 1.5, 0.1, 0.25, .triangle, gain: 0.2) }

    static let note: [String: Double] = ["F4": 349, "G4": 392, "A4": 440, "C5": 523, "D5": 587, "E5": 659, "F5": 698,
                                         "G5": 784, "C6": 1047]

    static let christmas: [String: Make] = [
        "start": { s, _ in
            s.sleigh(0, 0.9, 26)
            for (i, f) in ([523, 659, 784, 1047] as [Double]).enumerated() { s.bell(f, 0.15 + Double(i) * 0.12, 1.2, gain: 0.1) }
        },
        "open": { s, _ in s.bell(1568, 0, 0.6, gain: 0.1) },
        "joined": { s, f in s.bell(f * 2, 0, 0.8, gain: 0.12); s.sleigh(0.05, 0.25, 6) },
        "buzz": { s, f in buzz(&s, f); s.bell(f * 2, 0.05, 0.6, gain: 0.06) },
        "correct": { s, _ in
            for (i, f) in ([1047, 659 * 2, 784 * 2, 1047 * 2] as [Double]).enumerated() { s.bell(f, Double(i) * 0.07, 0.9, gain: 0.1) }
            s.sleigh(0.1, 0.5, 12)
        },
        "daily_double": { s, _ in
            s.sleigh(0, 1.1, 40)
            s.tone(300, 0, 0.6, .triangle, gain: 0.08, slideTo: 1200)
            for (i, f) in ([1568, 2093, 2637] as [Double]).enumerated() { s.bell(f, 0.6 + Double(i) * 0.08, 1, gain: 0.1) }
        },
        "final": { s, _ in for (i, f) in ([784, 1047, 659 * 2] as [Double]).enumerated() { s.bell(f, Double(i) * 0.4, 1.6, gain: 0.14) } },
        // The opening of "Jingle Bells" (James Lord Pierpont, 1857: public domain), on bells.
        "done": { s, _ in
            let q = 0.2
            let tune: [(String, Double)] = [("E5", 1), ("E5", 1), ("E5", 2), ("E5", 1), ("E5", 1), ("E5", 2),
                                            ("E5", 1), ("G5", 1), ("C5", 1.5), ("D5", 0.5), ("E5", 4)]
            var t = 0.0
            for (n, len) in tune { s.bell(note[n]! * 2, t, max(0.5, len * q * 2), gain: 0.13); t += len * q }
            s.sleigh(0, t, 50)
        },
    ]

    static let newyear: [String: Make] = [
        "start": { s, _ in s.horn(523, 0, 0.35); s.horn(698, 0.35, 0.6); s.firework(0.6) },
        "open": { s, _ in s.bell(1760, 0, 0.5, gain: 0.1) },
        "joined": { s, f in s.horn(f, 0, 0.25, gain: 0.06) },
        "buzz": { s, f in buzz(&s, f); s.bell(f * 2, 0.05, 0.5, gain: 0.05) },
        "correct": { s, _ in
            for (i, f) in ([523, 698, 440 * 2, 523 * 2] as [Double]).enumerated() { s.bell(f, Double(i) * 0.07, 0.8, gain: 0.1) }
            s.horn(698, 0.3, 0.3, gain: 0.05)
        },
        "daily_double": { s, _ in
            s.firework(0)
            s.firework(0.35)
            for (i, f) in ([1568, 2093, 2637] as [Double]).enumerated() { s.bell(f, 0.9 + Double(i) * 0.08, 1, gain: 0.1) }
        },
        "final": { s, _ in for (i, f) in ([523, 698, 440 * 2] as [Double]).enumerated() { s.horn(f, Double(i) * 0.4, 0.6, gain: 0.06) } },
        // The opening of "Auld Lang Syne" (traditional Scottish air: public domain), on bells,
        // then fireworks.
        "done": { s, _ in
            let q = 0.3
            let tune: [(String, Double)] = [("C5", 1), ("F5", 1.5), ("F5", 0.5), ("F5", 1), ("A4", 1), ("G4", 1.5),
                                            ("F4", 0.5), ("G4", 1), ("A4", 1), ("F4", 1.5), ("F4", 0.5), ("A4", 1),
                                            ("C5", 1), ("D5", 3)]
            var t = 0.0
            for (n, len) in tune { s.bell(note[n]! * 2, t, max(0.5, len * q * 2), gain: 0.13); t += len * q }
            s.firework(t)
            s.firework(t + 0.4)
            s.firework(t + 0.9)
        },
    ]
}

/// Decides which sounds to play, like tv.html: each new `event.seq` once, never for the state
/// that arrives on connecting, nothing while sound is off; and a chime when the host changes
/// the volume. Volume is perceptual: (volume / 100)².
public final class EventPlayer {
    public struct Play: Equatable, Sendable {
        public var type: String
        public var player: String?
        public var theme: String
        public var volume: Float

        public init(type: String, player: String? = nil, theme: String, volume: Float) {
            self.type = type; self.player = player; self.theme = theme; self.volume = volume
        }
    }

    private let output: (Play) -> Void
    private var lastSeq: Int?
    private var lastLevel: (on: Bool, volume: Int)?

    public init(output: @escaping (Play) -> Void) { self.output = output }

    /// After a disconnect: the next state is "the first after connecting" again.
    public func reset() { lastSeq = nil }

    public func update(_ s: HubState) {
        let st = s.game.settings, theme = s.theme?.id ?? "classic"
        let volume = Float(max(0, min(100, st.volume))) / 100
        if let last = lastLevel, last.volume != st.volume, st.soundOn {
            output(Play(type: "correct", player: nil, theme: "classic", volume: volume * volume))
        }
        lastLevel = (st.soundOn, st.volume)
        guard let e = s.game.event else { return }
        defer { lastSeq = e.seq }
        guard let last = lastSeq, e.seq != last, st.soundOn else { return }
        output(Play(type: e.type, player: e.player, theme: theme, volume: volume * volume))
    }
}
