import Foundation

/// A seasonal theme's sounds, from the hub's static/season.js: every one is made from an
/// instrument, a chord, an accent and the winner's tune.
struct Season: Sendable {
    enum Voice: Sendable { case bell, pluck, mallet, flute, brass, toy }
    enum Accent: Sendable { case heartbeat, drum, roll, spooky, blocks, shimmer }

    var voice: Voice
    /// Four notes, low to high.
    var chord: String
    /// Under the start, the Daily Double and the end.
    var accent: Accent
    /// Seconds per beat of the tune.
    var beat: Double
    /// "note:beats note:beats…", one beat when left out.
    var tune: String

    /// Every tune is in the public domain. The same as each theme's effects.js.
    static let all: [String: Season] = [
        // "Ode to Joy" (Beethoven, 1824)
        "valentines": Season(voice: .pluck, chord: "C5 E5 G5 C6", accent: .heartbeat, beat: 0.24,
                       tune: "E5 E5 F5 G5 G5 F5 E5 D5 C5 C5 D5 E5 E5:1.5 D5:0.5 D5:2"),
        // "The Irish Washerwoman" (traditional jig)
        "stpatricks": Season(voice: .flute, chord: "G5 B5 D6 G6", accent: .drum, beat: 0.13,
                       tune: "D6 C6 B5 G5 G5 D5 G5 G5 B5 G5 B5 D6 C6 B5 C6 B5 C6 A5 D6 C6 B5 G5 G5 G5:3"),
        // "Yankee Doodle" (traditional)
        "july4": Season(voice: .brass, chord: "C5 E5 G5 C6", accent: .roll, beat: 0.16,
                       tune: "C5 C5 D5 E5 C5 E5 D5:2 C5 C5 D5 E5 C5:2 B4:2 C5 C5 D5 E5 F5 E5 D5 C5 B4 G4 A4 B4 C5:2 C5:2"),
        // "In the Hall of the Mountain King" (Grieg, 1875)
        "halloween": Season(voice: .pluck, chord: "A4 C5 E5 A5", accent: .spooky, beat: 0.17,
                       tune: "A4 B4 C5 D5 E5 C5 E5:2 D#5 B4 D#5:2 D5 Bb4 D5:2 A4 B4 C5 D5 E5 C5 E5 A5 G5 E5 C5 E5 G5:4"),
        // "Simple Gifts" (Joseph Brackett, 1848)
        "thanksgiving": Season(voice: .pluck, chord: "F4 A4 C5 F5", accent: .blocks, beat: 0.42,
                       tune: "C5:0.5 C5:0.5 F5 F5:0.5 G5:0.5 A5:0.5 F5:0.5 A5:0.5 Bb5:0.5 C6 C6:0.5 Bb5:0.5 A5:2"),
        // "Happy Birthday to You" (Hill, 1893)
        "birthday": Season(voice: .toy, chord: "C5 E5 G5 C6", accent: .shimmer, beat: 0.36,
                       tune: "G4:0.75 G4:0.25 A4 G4 C5 B4:2 G4:0.75 G4:0.25 A4 G4 D5 C5:2 F5:0.75 F5:0.25 E5 C5 D5 C5:2"),
        // "Twinkle, Twinkle, Little Star" (traditional)
        "winter": Season(voice: .bell, chord: "C5 E5 G5 C6", accent: .shimmer, beat: 0.26,
                       tune: "C5 C5 G5 G5 A5 A5 G5:2 F5 F5 E5 E5 D5 D5 C5:2"),
        // "Spring" from The Four Seasons (Vivaldi, 1725)
        "easter": Season(voice: .flute, chord: "E5 G#5 B5 E6", accent: .blocks, beat: 0.25,
                       tune: "E5 G#5 G#5 G#5 F#5:0.5 E5:0.5 B5:3 B5:0.5 A5:0.5 G#5 G#5 G#5 F#5:0.5 E5:0.5 B5:3"),
        // "Take Me Out to the Ball Game" (Von Tilzer, 1908)
        "summer": Season(voice: .mallet, chord: "C5 E5 G5 C6", accent: .blocks, beat: 0.24,
                       tune: "C5:2 C6 A5 G5 E5 G5:3 D5:3 C5:2 C6 A5 G5 E5 G5:4"),
    ]

    /// "C4", "Eb5", "F#4" to hertz.
    static func hz(_ note: String) -> Double {
        let steps: [Character: Double] = ["C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11]
        let sharp = note.contains("#") ? 1.0 : note.contains("b") ? -1.0 : 0.0
        let octave = Double(String(note.last ?? "4")) ?? 4
        return 440 * pow(2, ((steps[note.first ?? "A"] ?? 9) + sharp + 12 * (octave + 1) - 69) / 12)
    }

    func play(_ v: Voice, _ f: Double, _ t: Double, _ d: Double, _ g: Double, on s: inout Synth) {
        switch v {
        case .bell: s.bell(f, t, d, gain: g)
        case .pluck: s.tone(f, t, d * 0.8, .triangle, gain: g * 1.5); s.tone(f * 2, t, d * 0.35, gain: g * 0.6)
        case .mallet: s.tone(f, t, d * 0.8, gain: g * 2); s.tone(f * 4, t, 0.09, gain: g * 0.7)
        case .flute: s.tone(f, t, d, gain: g * 1.7); s.tone(f * 2, t, d * 0.9, .triangle, gain: g * 0.25)
        case .brass: s.tone(f, t, d, .sawtooth, gain: g * 0.6); s.tone(f, t, d, .triangle, gain: g)
        case .toy:
            s.tone(f, t, d * 0.6, .triangle, gain: g * 1.4)
            s.tone(f * 3, t, 0.12, gain: g * 0.8)
            s.tone(f * 6.3, t, 0.05, gain: g * 0.4)
        }
    }

    func play(_ a: Accent, _ t: Double, on s: inout Synth) {
        switch a {
        case .heartbeat:
            for (i, at) in [0, 0.22, 0.9, 1.12].enumerated() {
                s.tone(i % 2 == 1 ? 58 : 72, t + at, 0.18, gain: i % 2 == 1 ? 0.3 : 0.4, slideTo: 42)
            }
        case .drum:
            for at in [0, 0.18, 0.36, 0.45, 0.54] { s.tone(170, t + at, 0.12, .triangle, gain: 0.25, slideTo: 90) }
        case .roll:
            for i in 0..<16 { s.tone(i % 2 == 1 ? 210 : 190, t + Double(i) * 0.045, 0.06, .square, gain: 0.02 + Double(i) * 0.003) }
        case .spooky:
            s.tone(440, t, 0.7, gain: 0.12, slideTo: 740)
            s.tone(740, t + 0.65, 0.8, gain: 0.12, slideTo: 392)
        case .blocks:
            for (i, at) in [0, 0.12, 0.24, 0.42].enumerated() { s.tone(i % 2 == 1 ? 900 : 1200, t + at, 0.06, .triangle, gain: 0.22) }
        case .shimmer:
            for (i, f) in ([2093, 2637, 3136, 2637, 3520, 4186] as [Double]).enumerated() { s.tone(f, t + Double(i) * 0.07, 0.35, gain: 0.05) }
        }
    }

    /// The sound for an event, or nil to use the classic one. `pitch`: the player's.
    func make(_ type: String, _ pitch: Double, on s: inout Synth) -> Bool {
        let c = chord.split(separator: " ").map { Self.hz(String($0)) }
        func up(_ t: Double, _ gap: Double, _ len: Double, _ gain: Double, _ s: inout Synth) {
            for (i, f) in c.enumerated() { play(voice, f, t + Double(i) * gap, len, gain, on: &s) }
        }
        switch type {
        case "start":
            play(accent, 0, on: &s)
            up(0.3, 0.13, 0.8, 0.11, &s)
        case "open":
            play(voice, c[3], 0, 0.4, 0.1, on: &s)
        case "joined":
            play(voice, pitch, 0, 0.25, 0.11, on: &s)
            play(voice, pitch * 1.5, 0.11, 0.4, 0.11, on: &s)
        case "buzz":
            Sounds.buzz(&s, pitch)
            play(voice, pitch * 2, 0.05, 0.4, 0.05, on: &s)
        case "correct":
            up(0, 0.08, 0.5, 0.12, &s)
            play(voice, c[3] * 1.5, 0.34, 0.7, 0.1, on: &s)
        case "daily_double":
            play(accent, 0, on: &s)
            s.tone(300, 0.5, 0.6, .triangle, gain: 0.1, slideTo: 1200)
            up(1.1, 0.08, 0.9, 0.12, &s)
        case "final":
            for (i, f) in c.prefix(3).enumerated() { play(voice, f, Double(i) * 0.4, 0.9, 0.14, on: &s) }
        case "done":
            var t = 0.0
            for n in tune.split(separator: " ") {
                let parts = n.split(separator: ":"), beats = parts.count > 1 ? Double(parts[1]) ?? 1 : 1
                play(voice, Self.hz(String(parts[0])), t, max(0.3, beats * beat * 1.15), 0.13, on: &s)
                t += beats * beat
            }
            play(accent, t, on: &s)
            up(t, 0.05, 1.4, 0.11, &s)
        default:
            return false
        }
        return true
    }
}
