import Foundation

/// The startup intro, in the style of a 16-bit console's title screen: a flight over a checkerboard
/// desert past the four players' buttons, then the buzzard drops in and the title slams down letter
/// by letter. It is drawn here pixel by pixel, on a small picture the app scales up without
/// smoothing, so it needs no video file and fits any screen. Everything is a function of the time.
///
/// `Sounds.intro` makes its music from the same `Timeline`.
public final class Intro {
    /// When things happen, in seconds.
    public struct Timeline: Equatable, Sendable {
        /// A player's button rushes past.
        public var buttons: [Double]
        /// The buzzard starts to fall, and lands on its buzzer.
        public var drop, land: Double
        /// Each letter of BUZZARD hits its place.
        public var letters: [Double]
        /// The title lights up.
        public var shine: Double
        /// The picture starts to break up into the app behind it, and is gone.
        public var leave, end: Double

        /// The Apple TV's.
        public static let full = Timeline(buttons: [0.8, 1.2, 1.6, 2.0], drop: 2.35, land: 2.8,
                                          letters: (0..<7).map { 3.2 + Double($0) * 0.2 }, shine: 4.8, leave: 6.4, end: 7)
        /// The iPad's and iPhone's: from the landing on.
        public static let short = Timeline(buttons: [], drop: 0.1, land: 0.5,
                                           letters: (0..<7).map { 0.7 + Double($0) * 0.08 }, shine: 1.4, leave: 2.3, end: 2.8)
    }

    /// Pixels as RGBA bytes, not premultiplied: a pixel is either opaque or all zeros.
    public struct Picture: Sendable {
        public let width, height: Int
        public fileprivate(set) var pixels: [UInt32]
    }

    /// The smallest picture everything fits on.
    public static let minWidth = 264, minHeight = 216

    /// The size to draw at for a screen of so many real pixels, and how many of them one of ours covers:
    /// always a whole number, so every pixel is the same size. The picture may be a little larger than the screen.
    public static func size(screenWidth w: Int, screenHeight h: Int) -> (width: Int, height: Int, scale: Int) {
        let scale = max(1, min(w / minWidth, h / minHeight))
        return ((w + scale - 1) / scale, (h + scale - 1) / scale, scale)
    }

    public let timeline: Timeline
    private let press: Bool
    private let sprites: [String: Sprite]

    /// `press`: show PRESS ANY BUTTON (for the TV's remote). Nil if the pictures are missing.
    public init?(_ timeline: Timeline, press: Bool) {
        guard let url = Bundle.module.url(forResource: "intro", withExtension: "sprites"),
              let data = try? Data(contentsOf: url), let sprites = Self.read([UInt8](data)) else { return nil }
        for name in ["mascot", "press"] + Self.title.map({ "letter-\($0)" }) + Self.players.map({ "button-\($0)" })
            where sprites[name] == nil { return nil }
        self.timeline = timeline
        self.press = press
        self.sprites = sprites
    }

    private static let title = Array("BUZZARD"), players = ["R", "G", "B", "Y"]

    // MARK: - Pictures

    struct Sprite {
        let width, height: Int
        let pixels: [UInt32]
    }

    /// The file Art/make_intro.py writes (the format is described there).
    static func read(_ b: [UInt8]) -> [String: Sprite]? {
        var at = 5
        guard b.count > 5, Array(b[0..<4]) == Array("BZS1".utf8) else { return nil }
        let colors = Int(b[4])
        guard b.count > at + colors * 3 else { return nil }
        let palette: [UInt32] = [0] + (0..<colors).map { rgb(b[at + $0 * 3], b[at + $0 * 3 + 1], b[at + $0 * 3 + 2]) }
        at += colors * 3
        let count = Int(b[at])
        at += 1
        var out: [String: Sprite] = [:]
        for _ in 0..<count {
            guard at < b.count, at + 1 + Int(b[at]) + 4 <= b.count else { return nil }
            let name = String(decoding: b[(at + 1)..<(at + 1 + Int(b[at]))], as: UTF8.self)
            at += 1 + Int(b[at])
            let w = Int(b[at]) << 8 | Int(b[at + 1]), h = Int(b[at + 2]) << 8 | Int(b[at + 3])
            at += 4
            guard w > 0, h > 0, at + w * h <= b.count, b[at..<(at + w * h)].allSatisfy({ $0 <= colors }) else { return nil }
            out[name] = Sprite(width: w, height: h, pixels: b[at..<(at + w * h)].map { palette[Int($0)] })
            at += w * h
        }
        return out
    }

    // MARK: - Colors (0xAABBGGRR, which is RGBA in memory)

    private static func rgb(_ r: UInt8, _ g: UInt8, _ b: UInt8) -> UInt32 {
        0xff00_0000 | UInt32(b) << 16 | UInt32(g) << 8 | UInt32(r)
    }

    /// `f` 0...256 of the way from a to b.
    @inline(__always) private static func mix(_ a: UInt32, _ b: UInt32, _ f: Int) -> UInt32 {
        let f = UInt32(max(0, min(256, f))), g = 256 - f
        let rb = ((a & 0xff00ff) &* g &+ (b & 0xff00ff) &* f) >> 8 & 0xff00ff
        let gg = ((a >> 8 & 0xff) &* g &+ (b >> 8 & 0xff) &* f) & 0xff00
        return 0xff00_0000 | rb | gg
    }

    private static let night = rgb(7, 0, 31), ink = rgb(43, 20, 42), white = rgb(255, 255, 255), zap = rgb(39, 193, 169)
    private static let cream = rgb(252, 236, 192), gold = rgb(255, 191, 63), coral = rgb(255, 128, 103)
    private static let playerColors = [rgb(229, 57, 53), rgb(67, 160, 71), rgb(30, 136, 229), rgb(253, 216, 53)]
    /// The sky in bands, from the top to the horizon.
    private static let sky = [night, rgb(18, 4, 52), rgb(35, 3, 58), rgb(53, 16, 86), rgb(92, 26, 104), rgb(150, 44, 108),
                              rgb(210, 78, 100), rgb(255, 128, 103)]
    private static let bayer = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]

    private struct Star { var x, y, phase: Double; var bright: Bool }
    private static let stars: [Star] = {
        var r = SplitMix(1991)
        return (0..<90).map { _ in Star(x: r.next(), y: r.next(), phase: r.next() * 2 * .pi, bright: r.next() < 0.25) }
    }()

    private struct Bit { var side, vx, vy, spin: Double; var color, size: Int }
    private static let confetti: [Bit] = {
        var r = SplitMix(1994)
        return (0..<70).map { i in
            Bit(side: i % 2 == 0 ? -1 : 1, vx: 20 + r.next() * 120, vy: -90 - r.next() * 150, spin: 6 + r.next() * 10,
                color: i / 2 % 4, size: r.next() < 0.4 ? 3 : 2)
        }
    }()

    // MARK: - A frame

    /// The picture at `t` seconds.
    public func frame(at t: Double, width: Int, height: Int) -> Picture {
        var out = Picture(width: width, height: height, pixels: [UInt32](repeating: Self.night, count: width * height))
        out.pixels.withUnsafeMutableBufferPointer { draw(Canvas(p: $0, w: width, h: height), t) }
        return out
    }

    private func draw(_ c: Canvas, _ t: Double) {
        let tl = timeline
        // Landing shakes the whole picture for a moment.
        let since = t - tl.land
        let shake = since >= 0 && since < 0.35 ? Int((5 * (1 - since / 0.35) * cos(since * 70)).rounded()) : 0
        let cx = c.w / 2, cy = c.h / 2 + shake, horizon = cy - 4

        // The camera sways until the landing, then the ground slows to a drift.
        let calm = max(0, min(1, (tl.land - t) / 0.5))
        let sway = sin(t * 1.9) * 26 * calm
        let speed = 9.0, drift = 0.9
        let distance = since < 0 ? t * speed : tl.land * speed + drift * since + (speed - drift) * 0.25 * (1 - exp(-since / 0.25))

        drawSky(c, t, horizon: horizon, sway: sway)
        drawGround(c, horizon: horizon, distance: distance, sway: sway, dim: since > 0 ? min(90, Int(since * 200)) : 0)
        drawButtons(c, t, cx: cx, horizon: horizon)

        let feet = cy + 14
        if since >= 0 { drawImpact(c, since, cx: cx, feet: feet) }
        if t >= tl.drop { drawMascot(c, t, cx: cx, feet: feet) }
        drawTitle(c, t, cx: cx, top: cy + 20)
        if t > tl.shine { drawConfetti(c, t - tl.shine, cx: cx, top: cy + 40) }
        // On for two thirds of each 0.6 seconds, like a coin slot's.
        if press, t > tl.shine + 0.4, (t - tl.shine - 0.4).truncatingRemainder(dividingBy: 0.6) < 0.4, let s = sprites["press"] {
            c.draw(s, x: cx - s.width / 2, y: cy + 78)
        }

        // Two soft flashes, seconds apart: well under what bothers people sensitive to flashing.
        for (at, strength, time) in [(tl.land, 130.0, 0.16), (tl.shine, 100.0, 0.22)] where t >= at && t < at + time {
            c.tint(Self.cream, Int(strength * (1 - (t - at) / time)))
        }
        if t < 0.35 { c.tint(Self.night, 256 - Int(t / 0.35 * 256)) }
        if t > tl.leave { breakUp(c, (t - tl.leave) / (tl.end - tl.leave)) }
    }

    private func drawSky(_ c: Canvas, _ t: Double, horizon: Int, sway: Double) {
        let bands = Self.sky.count
        for y in 0..<max(0, min(c.h, horizon)) {
            let f = Int(pow(Double(y) / Double(max(1, horizon)), 1.5) * Double((bands - 1) * 16))
            for x in 0..<c.w {
                let i = f / 16 + (f % 16 > Self.bayer[(y & 3) * 4 + (x & 3)] ? 1 : 0)
                c.p[y * c.w + x] = Self.sky[min(bands - 1, i)]
            }
        }
        for s in Self.stars {
            let x = Int(s.x * Double(c.w + 40) - 20 - sway * 0.2), y = Int(s.y * Double(horizon) * 0.62)
            let glow = 0.5 + 0.5 * sin(t * 5 + s.phase)
            c.blend(x, y, Self.cream, Int((s.bright ? 120 + 136 * glow : 60 + 90 * glow)))
            if s.bright, glow > 0.85 {
                for (dx, dy) in [(1, 0), (-1, 0), (0, 1), (0, -1)] { c.blend(x + dx, y + dy, Self.cream, 80) }
            }
        }
        // The sun, with the stripes every 90s sunset had.
        let r = 54, sx = c.w / 2 - Int(sway * 0.35), sy = horizon - 32
        for dy in -r...r where sy + dy < horizon {
            let y = sy + dy, half = Int(Double(r * r - dy * dy).squareRoot())
            let gap = dy > -10 ? (dy + 10) / 8 + 1 : 0          // thicker towards the horizon
            if dy > -10, (dy + 10) % 9 < gap { continue }
            let f = (dy + r) * 256 / (2 * r)
            let color = f < 128 ? Self.mix(Self.cream, Self.gold, f * 2) : Self.mix(Self.gold, Self.coral, (f - 128) * 2)
            for x in (sx - half)...(sx + half) { c.set(x, y, color) }
        }
        // Two rows of mesas, the near one moving more.
        for (depth, color, tall, step, seed) in [(0.5, Self.sky[4], 15.0, 46, 3), (0.9, Self.sky[3], 9.0, 34, 11)] {
            for x in 0..<c.w {
                let at = x + 4000 - c.w / 2 + Int(sway * depth), n = at / step, k = at % step
                let h = Double((n &* 7919 &+ seed &* 131) % 17) / 16
                guard h > 0.3 else { continue }
                let edge = min(k, step - 1 - k)                                 // steep sides, flat tops
                let up = Int(min(tall * h, Double(edge) * 2.2))
                for y in (horizon - up)..<horizon where up > 0 { c.set(x, y, color) }
            }
        }
    }

    /// The checkerboard in perspective ("Mode 7").
    private func drawGround(_ c: Canvas, horizon: Int, distance: Double, sway: Double, dim: Int) {
        let light = Self.mix(Self.rgb(150, 74, 160), Self.night, dim), dark = Self.mix(Self.rgb(66, 24, 104), Self.night, dim)
        let haze = Self.sky[6]
        for y in max(0, horizon)..<c.h {
            let below = Double(y - horizon) + 0.7
            let z = 90 / below                                                  // how far away this row is
            let row = Int((z + distance).rounded(.down)), across = z / 58
            let far = Int(256 * max(0, min(1, 1.25 - below / 22)))              // into the haze at the horizon
            let a = Self.mix(light, haze, far), b = Self.mix(dark, haze, far)
            var u = (Double(-c.w / 2) + sway * (1 + below / 60)) * across + 4096
            for x in 0..<c.w {
                c.p[y * c.w + x] = (Int(u) + row) & 1 == 0 ? a : b
                u += across
            }
        }
    }

    /// The players' buttons come from the horizon, left and right in turn, and pass the camera.
    private func drawButtons(_ c: Canvas, _ t: Double, cx: Int, horizon: Int) {
        for (i, at) in timeline.buttons.enumerated().reversed() {                // the farthest first
            let ahead = at - t
            guard ahead > -0.12, ahead < 1.1, let s = sprites["button-\(Self.players[i % 4])"] else { continue }
            let scale = 0.42 / (ahead + 0.16)
            let x = Double(cx) + (i % 2 == 0 ? -1 : 1) * 36 * scale, y = Double(horizon) + 26 * scale
            c.draw(s, centerX: x, bottom: y, scaleX: scale, scaleY: scale)
        }
    }

    private func drawMascot(_ c: Canvas, _ t: Double, cx: Int, feet: Int) {
        guard let s = sprites["mascot"] else { return }
        let tl = timeline
        var bottom = Double(feet), sx = 1.0, sy = 1.0
        if t < tl.land {
            let f = (t - tl.drop) / (tl.land - tl.drop)
            bottom -= (1 - f * f) * Double(feet + 10)
            sx = 0.92; sy = 1.1                                                 // stretched by the speed
        } else {
            let k = t - tl.land, squash = 0.34 * exp(-k * 7) * cos(k * 24)      // flat, then springy
            sx = 1 + squash * 0.8; sy = 1 - squash
            let hop = t - tl.shine                                              // a hop as the title lights up
            if hop > 0, hop < 0.36 { bottom -= 14 * sin(hop / 0.36 * .pi) }
        }
        c.draw(s, centerX: Double(cx), bottom: bottom, scaleX: sx, scaleY: sy)
    }

    /// Dust, a ring over the ground and sparks from the buzzer.
    private func drawImpact(_ c: Canvas, _ k: Double, cx: Int, feet: Int) {
        guard k < 0.7 else { return }
        let r = 20 + 260 * k, fade = Int(256 * (1 - k / 0.7))
        for i in 0..<720 {
            let a = Double(i) / 720 * 2 * .pi
            for w in 0..<3 { c.blend(cx + Int((r + Double(w)) * cos(a)), feet + Int((r + Double(w)) * 0.22 * sin(a)), Self.zap, fade) }
        }
        for i in 0..<18 {
            let side = i % 2 == 0 ? -1.0 : 1.0, v = 50 + Double(i * 37 % 90)
            let x = cx + Int(side * (22 + v * (1 - exp(-k * 5)) * 0.9)), y = feet - Int(Double(i * 23 % 20) * k * 2.2)
            let size = max(0, Int(5 * (1 - k / 0.6)))
            c.fill(x - size / 2, y - size, size, size, Self.cream)
        }
        for i in 0..<10 {
            let a = Double(i) / 10 * 2 * .pi, d = 14 + 190 * k
            c.fill(cx - 36 + Int(d * cos(a)), feet - 26 + Int(d * sin(a)), 3, 3, i % 2 == 0 ? Self.zap : Self.gold)
        }
    }

    private func drawTitle(_ c: Canvas, _ t: Double, cx: Int, top: Int) {
        let letters = Self.title.compactMap { sprites["letter-\($0)"] }, overlap = 4
        var x = cx - (letters.reduce(0) { $0 + $1.width - overlap } + overlap) / 2
        let left = x
        // The light sweeps over once, slanted.
        let sweep = t > timeline.shine ? Int(Double(left) - 40 + (t - timeline.shine) * 520) : nil
        for (i, s) in letters.enumerated() {
            defer { x += s.width - overlap }
            let at = timeline.letters[i], ahead = at - t, flight = 0.26
            guard ahead < flight else { continue }
            var y = Double(top + 48)
            if ahead > 0 {                                                      // in from right behind the camera
                let scale = 1 + 7 * pow(ahead / flight, 1.6)
                let from = Double(cx) + (Double(x + s.width / 2 - cx)) * scale
                c.draw(s, centerX: from, bottom: y + 40 * (scale - 1), scaleX: scale, scaleY: scale)
                continue
            }
            let k = t - at
            y += 5 * exp(-k * 12) * cos(k * 40)                                 // it thumps into place
            let wave = t - timeline.shine - 0.35 - Double(i) * 0.06             // and later they ripple once
            if wave > 0, wave < 0.3 { y -= 6 * sin(wave / 0.3 * .pi) }
            c.draw(s, x: x, y: Int(y.rounded()) - 48, sweep: sweep)
            if k < 0.22 {
                for j in 0..<8 {
                    let a = (Double(j) + 0.5) / 8 * 2 * .pi, d = 16 + k * 130
                    c.fill(x + s.width / 2 + Int(d * cos(a)), top + 24 + Int(d * sin(a)), 2, 2, j % 2 == 0 ? Self.cream : Self.gold)
                }
            }
        }
        // Twinkles on the chrome.
        guard t > timeline.shine + 0.3 else { return }
        for (i, (dx, dy)) in [(12, 6), (75, 12), (118, 4), (168, 14), (203, 5)].enumerated() {
            let p = ((t - timeline.shine) * 1.3 + Double(i) * 0.37).truncatingRemainder(dividingBy: 1)
            let size = Int(6 * sin(p * .pi)) - 1
            guard size > 0 else { continue }
            for d in -size...size {
                c.set(left + dx + d, top + dy, Self.white)
                c.set(left + dx, top + dy + d, Self.white)
            }
        }
    }

    private func drawConfetti(_ c: Canvas, _ k: Double, cx: Int, top: Int) {
        for b in Self.confetti {
            let x = Double(cx) + b.side * (118 - b.vx * k), y = Double(top) + b.vy * k + 150 * k * k
            let thin = abs(sin(k * b.spin)) < 0.4                               // turning in the air
            c.fill(Int(x), Int(y), b.size, thin ? 1 : b.size, Self.playerColors[b.color])
        }
    }

    /// Blocks drop out from the middle outward until only the app is left.
    private func breakUp(_ c: Canvas, _ f: Double) {
        let size = 8, middle = (Double(c.w) / 2, Double(c.h) / 2)
        let reach = (middle.0 * middle.0 + middle.1 * middle.1).squareRoot()
        for by in 0...(c.h / size) {
            for bx in 0...(c.w / size) {
                let dx = Double(bx * size + 4) - middle.0, dy = Double(by * size + 4) - middle.1
                let turn = Double((bx &* 73 &+ by &* 151 &+ bx &* by &* 31) % 64) / 64
                if (dx * dx + dy * dy).squareRoot() / reach * 0.7 + turn * 0.28 < f { c.fill(bx * size, by * size, size, size, 0) }
            }
        }
    }

    // MARK: - Drawing

    private struct Canvas {
        let p: UnsafeMutableBufferPointer<UInt32>
        let w, h: Int

        @inline(__always) func set(_ x: Int, _ y: Int, _ color: UInt32) {
            if x >= 0, y >= 0, x < w, y < h { p[y * w + x] = color }
        }

        @inline(__always) func blend(_ x: Int, _ y: Int, _ color: UInt32, _ f: Int) {
            if x >= 0, y >= 0, x < w, y < h { p[y * w + x] = Intro.mix(p[y * w + x], color, f) }
        }

        func fill(_ x: Int, _ y: Int, _ width: Int, _ height: Int, _ color: UInt32) {
            for yy in max(0, y)..<max(0, y, min(h, y + height)) {
                for xx in max(0, x)..<max(0, x, min(w, x + width)) { p[yy * w + xx] = color }
            }
        }

        func tint(_ color: UInt32, _ f: Int) {
            for i in p.indices { p[i] = Intro.mix(p[i], color, f) }
        }

        /// As it is; `sweep` is where a slanted band of light crosses it.
        func draw(_ s: Sprite, x: Int, y: Int, sweep: Int? = nil) {
            for sy in max(0, -y)..<max(0, -y, min(s.height, h - y)) {
                for sx in max(0, -x)..<max(0, -x, min(s.width, w - x)) {
                    var color = s.pixels[sy * s.width + sx]
                    guard color != 0 else { continue }
                    if let sweep, color != Intro.ink {
                        let d = x + sx + sy / 2 - sweep
                        if d >= 0, d < 22 { color = Intro.mix(color, Intro.white, d < 4 || d > 17 ? 110 : 220) }
                    }
                    p[(y + sy) * w + x + sx] = color
                }
            }
        }

        /// Scaled the way a console did it: whole pixels, no smoothing.
        func draw(_ s: Sprite, centerX: Double, bottom: Double, scaleX: Double, scaleY: Double) {
            let dw = Int((Double(s.width) * scaleX).rounded()), dh = Int((Double(s.height) * scaleY).rounded())
            guard dw > 0, dh > 0 else { return }
            let x = Int((centerX - Double(dw) / 2).rounded()), y = Int(bottom.rounded()) - dh
            for dy in max(0, -y)..<max(0, -y, min(dh, h - y)) {
                let row = dy * s.height / dh * s.width
                for dx in max(0, -x)..<max(0, -x, min(dw, w - x)) {
                    let color = s.pixels[row + dx * s.width / dw]
                    if color != 0 { p[(y + dy) * w + x + dx] = color }
                }
            }
        }
    }
}
