import Foundation

extension Sounds {
    /// The intro's music and effects, on an imagined console's few channels, in time with its pictures.
    public static func intro(_ tl: Intro.Timeline) -> [Float] {
        var s = Synth(seed: 16)
        let step = 0.1                                          // sixteenths at 150 beats a minute

        // The flight: a running bass and arpeggio over Am, F and G, and each player's own note.
        if let first = tl.buttons.first {
            let chords: [(Double, [Double])] = [(110, [440, 523, 659]), (87.3, [349, 440, 523]), (98, [392, 494, 587])]
            for i in 0..<Int((tl.drop / step).rounded(.down)) {
                let (root, notes) = chords[min(chords.count - 1, Int(Double(i) * step / first))]
                let at = Double(i) * step
                s.tone(i % 2 == 0 ? root : root * 2, at, 0.09, .triangle, gain: 0.3)
                s.tone(notes[[0, 1, 2, 1][i % 4]], at, 0.08, .square, gain: 0.045)
                if i % 4 == 0 { kick(&s, at) }
                s.noise(at, i % 4 == 2 ? 0.1 : 0.03, gain: i % 4 == 2 ? 0.09 : 0.035, hold: i % 4 == 2 ? 3 : 1)
            }
            for (at, player) in zip(tl.buttons, ["R", "G", "B", "Y"]) {
                buzz(&s, pitch[player]!, at)
            }
        }

        // The fall, the landing, and the buzzer it lands on.
        s.tone(1500, tl.drop, tl.land - tl.drop, .square, gain: 0.07, slideTo: 260)
        kick(&s, tl.land, gain: 0.55)
        s.noise(tl.land, 0.4, gain: 0.2, hold: 7)
        s.tone(130, tl.land, 0.28, .sawtooth, gain: 0.15)
        s.tone(138, tl.land, 0.28, .square, gain: 0.1)

        // B-U-Z-Z-A-R-D, up the scale.
        for (at, f) in zip(tl.letters, [523, 587, 659, 784, 880, 988, 1047] as [Double]) {
            kick(&s, at)
            s.noise(at, 0.07, gain: 0.09, hold: 4)
            s.tone(f, at, 0.17, .square, gain: 0.1)
            s.tone(f / 2, at, 0.17, .triangle, gain: 0.2)
        }

        // The title lights up: a big C chord with a run on top.
        let ring = tl.end - tl.shine - 0.1
        kick(&s, tl.shine, gain: 0.5)
        s.noise(tl.shine, min(1.2, ring), gain: 0.13, hold: 1)
        s.tone(130.8, tl.shine, ring, .triangle, gain: 0.32)
        for f in [523.25, 659.25, 784] { s.tone(f, tl.shine, ring, .square, gain: 0.06) }
        for (i, f) in ([1047, 1319, 1568, 2093, 1568, 2093, 2637] as [Double]).enumerated() {
            s.tone(f, tl.shine + Double(i) * 0.07, i == 6 ? 0.5 : 0.1, .square, gain: 0.07)
        }
        return s.output
    }

    private static func kick(_ s: inout Synth, _ at: Double, gain: Double = 0.35) {
        s.tone(170, at, 0.13, .triangle, gain: gain, slideTo: 45)
    }

    private static func buzz(_ s: inout Synth, _ f: Double, _ at: Double) {
        s.tone(f, at, 0.12, .square, gain: 0.11)
        s.tone(f * 1.5, at + 0.1, 0.22, .triangle, gain: 0.17)
    }
}
