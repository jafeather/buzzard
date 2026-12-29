import Foundation

/// The hub's sound effects, made the way static/sounds.js makes them (tones and bells, no audio
/// files), rendered to mono PCM at 44.1 kHz so the app can play them with no delay.
public struct Synth: Sendable {
    public static let rate = 44_100.0

    public enum Wave: Sendable { case sine, triangle, square, sawtooth }

    public private(set) var samples: [Float] = []
    private var rng: SplitMix

    /// `seed` makes the random sleigh bells and crackles the same every time (and testable).
    public init(seed: UInt64 = 1) { rng = SplitMix(seed) }

    /// sounds.js tone(): exponential rise to `gain` in 10 ms, exponential fall to 0.0001 at
    /// `dur`, an optional exponential pitch slide; the oscillator stops 50 ms after `dur`.
    public mutating func tone(_ freq: Double, _ start: Double, _ dur: Double, _ wave: Wave = .sine,
                              gain: Double = 0.25, slideTo: Double? = nil) {
        let first = Int(start * Self.rate), count = Int((dur + 0.05) * Self.rate)
        if samples.count < first + count { samples += [Float](repeating: 0, count: first + count - samples.count) }
        // Exponential ramps as a running product: one multiply per sample per curve.
        let rise = Int(0.01 * Self.rate), fall = max(1, Int(dur * Self.rate) - rise)
        let up = pow(gain / 0.0001, 1 / Double(rise)), down = pow(0.0001 / gain, 1 / Double(fall))
        let slide = slideTo.map { pow($0 / freq, 1 / (dur * Self.rate)) } ?? 1
        var env = 0.0001, f = freq, phase = 0.0
        for k in 0..<count {
            let dt = f / Self.rate
            samples[first + k] += Float(env * Self.wave(wave, phase, dt))
            phase += dt
            if phase >= 1 { phase -= 1 }
            if k < rise { env *= up } else if k < rise + fall { env *= down } else { env = 0.0001 }
            if Double(k) < dur * Self.rate { f *= slide }
        }
    }

    /// sounds.js bell(): four inharmonic partials with a long ring.
    public mutating func bell(_ freq: Double, _ start: Double = 0, _ dur: Double = 0.9, gain: Double = 0.12) {
        for (m, g) in [(1.0, 1.0), (2.76, 0.5), (5.4, 0.25), (8.9, 0.12)] where freq * m < 16_000 {
            tone(freq * m, start, dur / (1 + m * 0.25), .sine, gain: gain * g)
        }
    }

    /// The Christmas theme's sleigh bells: `n` tiny high bells at random times.
    public mutating func sleigh(_ start: Double = 0, _ dur: Double = 0.7, _ n: Int = 18) {
        for _ in 0..<n {
            let f = 2600 + rng.next() * 1800, at = start + rng.next() * dur
            bell(f, at, 0.18, gain: 0.05)
        }
    }

    /// The New Year's theme's party horn: a buzzy reed that blows up to its note and wobbles.
    public mutating func horn(_ freq: Double, _ start: Double = 0, _ dur: Double = 0.5, gain: Double = 0.07) {
        tone(freq * 0.7, start, 0.08, .sawtooth, gain: gain, slideTo: freq)
        tone(freq, start + 0.07, dur, .sawtooth, gain: gain)
        tone(freq * 1.01, start + 0.07, dur, .square, gain: gain * 0.4)
    }

    /// The New Year's theme's firework: a whistle going up, then a pop and crackle.
    public mutating func firework(_ start: Double = 0) {
        tone(700, start, 0.45, .sine, gain: 0.05, slideTo: 2200)
        tone(90, start + 0.45, 0.35, .triangle, gain: 0.2, slideTo: 40)
        for _ in 0..<10 {
            let f = 2200 + rng.next() * 2400, at = start + 0.5 + rng.next() * 0.6
            bell(f, at, 0.12, gain: 0.04)
        }
    }

    /// An old console's noise channel, for drums and explosions: a random level kept for `hold`
    /// samples (more is deeper), fading like `tone`.
    public mutating func noise(_ start: Double, _ dur: Double, gain: Double, hold: Int = 1) {
        let first = Int(start * Self.rate), count = max(1, Int(dur * Self.rate))
        if samples.count < first + count { samples += [Float](repeating: 0, count: first + count - samples.count) }
        let down = pow(0.0001 / gain, 1 / Double(count))
        var env = gain, level = 0.0
        for k in 0..<count {
            if k % max(1, hold) == 0 { level = rng.next() * 2 - 1 }
            samples[first + k] += Float(env * level)
            env *= down
        }
    }

    /// The finished sound. Overlapping tones can add up past full scale, which the browser
    /// would clip; this scales the whole sound down instead.
    public var output: [Float] {
        let peak = samples.map(abs).max() ?? 0
        return peak > 0.98 ? samples.map { $0 * 0.98 / peak } : samples
    }

    /// Samples as a 16-bit mono WAV file.
    public static func wav(_ samples: [Float], volume: Float = 1) -> Data {
        var d = Data()
        func put<T: FixedWidthInteger>(_ v: T) { withUnsafeBytes(of: v.littleEndian) { d.append(contentsOf: $0) } }
        let bytes = UInt32(samples.count * 2), rate = UInt32(Self.rate)
        d.append(contentsOf: Array("RIFF".utf8)); put(36 + bytes); d.append(contentsOf: Array("WAVEfmt ".utf8))
        put(UInt32(16)); put(UInt16(1)); put(UInt16(1)); put(rate); put(rate * 2); put(UInt16(2)); put(UInt16(16))
        d.append(contentsOf: Array("data".utf8)); put(bytes)
        for s in samples { put(Int16(max(-1, min(1, s * volume)) * 32767)) }
        return d
    }

    /// Band-limited (PolyBLEP) square and sawtooth, like Web Audio's oscillators.
    static func wave(_ w: Wave, _ p: Double, _ dt: Double) -> Double {
        switch w {
        case .sine: return sin(2 * .pi * p)
        case .triangle: return 4 * abs((p + 0.75).truncatingRemainder(dividingBy: 1) - 0.5) - 1
        case .sawtooth: return 2 * p - 1 - blep(p, dt)
        case .square:
            return (p < 0.5 ? 1 : -1) + blep(p, dt) - blep((p + 0.5).truncatingRemainder(dividingBy: 1), dt)
        }
    }

    private static func blep(_ t: Double, _ dt: Double) -> Double {
        if t < dt { let x = t / dt; return x + x - x * x - 1 }
        if t > 1 - dt { let x = (t - 1) / dt; return x * x + x + x + 1 }
        return 0
    }
}

/// A small seeded random generator (0..<1).
struct SplitMix: Sendable {
    private var state: UInt64
    init(_ seed: UInt64) { state = seed }
    mutating func next() -> Double {
        state &+= 0x9E37_79B9_7F4A_7C15
        var z = state
        z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
        z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
        return Double((z ^ (z >> 31)) >> 11) / Double(1 << 53)
    }
}
