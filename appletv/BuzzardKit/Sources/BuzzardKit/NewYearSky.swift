import Foundation

/// The New Year's sky from themes/newyear/effects.js: confetti falling all the time, and fireworks
/// near the top corners, away from the board's middle. Everything is a function of the time
/// (seeded, nothing stored per frame), on a 1920×1080 screen.
public enum NewYearSky {
    public static let colors = ["#ffd35a", "#fff6e0", "#3fc9b4", "#ff6f91", "#bfa2ff", "#ffb13b"]
    static let width = 1920.0, height = 1080.0

    public struct Confetto: Equatable, Sendable {
        /// The center, the size as it tumbles, and the turn in radians.
        public var x, y, width, height, angle, opacity: Double
        /// Index into `colors`.
        public var color: Int
    }

    public struct Spark: Equatable, Sendable {
        public var x, y, opacity: Double
        public var color: Int
    }

    private struct Bit: Sendable { var x, y, w, h, v, spin, vs, sway, a: Double; var color: Int }
    private static let bits: [Bit] = {
        var r = SplitMix(2027)
        return (0..<65).map { _ in
            Bit(x: r.next() * width, y: r.next() * height, w: 6 + r.next() * 6, h: 3 + r.next() * 3,
                v: 40 + r.next() * 50, spin: r.next() * 2 * .pi, vs: 2 + r.next() * 4,
                sway: r.next() * 2 * .pi, a: 0.55 + r.next() * 0.4, color: Int(r.next() * Double(colors.count)))
        }
    }()

    public static func confetti(at t: Double) -> [Confetto] {
        bits.map { b in
            let spin = b.spin + b.vs * t, flat = abs(cos(spin * 1.7))       // edge-on as it tumbles
            return Confetto(x: b.x - 15 * cos(b.sway + 1.2 * t),
                            y: (b.y + b.v * t).truncatingRemainder(dividingBy: height + 24) - 12,
                            width: b.w * 2, height: b.h * 2 * flat + 1, angle: spin, opacity: b.a, color: b.color)
        }
    }

    /// How long a burst lasts, in seconds.
    static let burstLife = 1.25

    /// The sparks in the air at `t`. `often` (the title screen): a burst every 0.9 to 2.1 s;
    /// otherwise every 7 to 13 s.
    public static func sparks(at t: Double, often: Bool) -> [Spark] {
        let every = often ? 1.5 : 10.0, slot = Int((t / every).rounded(.down))
        return [slot - 1, slot].flatMap { burst($0, every: every, jitter: often ? 0.6 : 3, at: t) }
    }

    private static func burst(_ slot: Int, every: Double, jitter: Double, at t: Double) -> [Spark] {
        var r = SplitMix(UInt64(bitPattern: Int64(slot)) &* 0x2545_F491_4F6C_DD1D)
        let age = t - Double(slot) * every - r.next() * jitter
        guard age >= 0, age < burstLife else { return [] }
        let x = ((r.next() < 0.5 ? 0.04 : 0.76) + r.next() * 0.2) * width, y = (0.08 + r.next() * 0.25) * height
        let color = Int(r.next() * Double(colors.count))
        // effects.js, 30 steps a second: speed × 0.96 (drag), then + 2 px/s down (gravity).
        let n = age * 30, drag = (1 - pow(0.96, n)) / 0.04, fall = 2 / 0.04 * (n - drag)
        return (0..<36).map { i in
            let a = Double(i) / 36 * 2 * .pi + r.next() * 0.1, speed = 120 + r.next() * 90
            return Spark(x: x + cos(a) * speed * drag / 30, y: y + (sin(a) * speed * drag + fall) / 30,
                         opacity: 1 - age / burstLife, color: color)
        }
    }
}
