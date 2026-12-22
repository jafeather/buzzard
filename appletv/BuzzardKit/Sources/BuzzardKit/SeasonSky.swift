import Foundation

/// The seasonal themes' little pictures (`theme.bits`) drifting over the screen, from the hub's
/// static/season.js. Everything is a function of the time (seeded, nothing stored per frame), on a
/// 1920×1080 screen.
public enum SeasonSky {
    /// `fall` (and turn), `rise` (upright, swaying) or `fly` (across, bobbing).
    public enum Move: Equatable, Sendable { case fall, rise, fly }

    public struct Sprite: Equatable, Sendable {
        /// Index into the theme's pictures.
        public var picture: Int
        /// The center, the size, and the turn in radians.
        public var x, y, size, angle, opacity: Double
    }

    static let width = 1920.0, height = 1080.0
    static let onTitle = 16, inPlay = 7

    private struct Bit: Sendable { var x, y, size, v, turn, spin, sway, dir, a: Double }
    private static let bits: [Bit] = {
        var r = SplitMix(2028)
        return (0..<onTitle).map { _ in
            Bit(x: r.next(), y: r.next(), size: 34 + r.next() * 26, v: 30 + r.next() * 35, turn: r.next() * 2 * .pi,
                spin: (r.next() - 0.5) * 1.2, sway: r.next() * 2 * .pi, dir: r.next() < 0.5 ? -1 : 1, a: 0.75 + r.next() * 0.25)
        }
    }()

    /// The pictures at time `t`: lively on the title screen; during play only a few, small and faint.
    public static func sprites(_ moves: [Move], at t: Double, title: Bool) -> [Sprite] {
        guard !moves.isEmpty else { return [] }
        return bits.prefix(title ? onTitle : inPlay).enumerated().map { i, b in
            let picture = i % moves.count, sway = b.sway + 1.1 * t
            let x, y, angle: Double
            switch moves[picture] {
            case .fly:
                x = wrap(b.x * width + b.dir * b.v * 1.6 * t, width + 150) - 75
                y = b.y * height + sin(sway * 2) * 22
                angle = sin(sway * 2) * 0.18
            case .rise:
                x = b.x * width + sin(sway) * 18
                y = wrap(b.y * height - b.v * t, height + 80) - 40
                angle = sin(sway) * 0.14
            case .fall:
                x = b.x * width + sin(sway) * 18
                y = wrap(b.y * height + b.v * t, height + 80) - 40
                angle = b.turn + b.spin * t
            }
            return Sprite(picture: picture, x: x, y: y, size: title ? b.size : b.size * 0.65, angle: angle,
                          opacity: title ? b.a * clear(x, y) : b.a * 0.5)
        }
    }

    /// The title screen's two QR cards stay clear, even when a long address widens them, so phones can scan them: 1 away from them, 0 over them.
    static func clear(_ x: Double, _ y: Double) -> Double {
        let u = x / width, v = y / height
        let dx = max(0, min(u, 1 - u) - 0.43), dy = max(0, 0.71 - v, v - 0.97)
        return min(1, (dx * dx + dy * dy).squareRoot() / 0.05)
    }

    /// How long the Daily Double's burst lasts, in seconds.
    public static let burstLife = 2.0

    /// The Daily Double: pictures thrown out from the middle, `age` seconds ago.
    public static func burst(pictures: Int, age: Double) -> [Sprite] {
        guard pictures > 0, age >= 0, age < burstLife else { return [] }
        var r = SplitMix(4242)
        let drag = (1 - exp(-0.9 * age)) / 0.9                          // seconds of travel left after drag
        let fall = 320 / 0.9 * (age - drag)
        return (0..<28).map { i in
            let a = Double(i) / 28 * 2 * .pi + r.next() * 0.2, v = 380 + r.next() * 420
            let size = 40 + r.next() * 30, turn = r.next() * 2 * .pi, spin = (r.next() - 0.5) * 5
            return Sprite(picture: i % pictures, x: width / 2 + cos(a) * v * drag,
                          y: height * 0.42 + (sin(a) * v - 160) * drag + fall, size: size, angle: turn + spin * age,
                          opacity: min(1, (1 - age / burstLife) * 2))
        }
    }

    private static func wrap(_ v: Double, _ m: Double) -> Double {
        let r = v.truncatingRemainder(dividingBy: m)
        return r < 0 ? r + m : r
    }
}
