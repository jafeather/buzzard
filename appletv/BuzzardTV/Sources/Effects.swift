import BuzzardKit
import SwiftUI

/// Diagonal red and white stripes (the Christmas countdown bar and score cards).
struct CandyStripe: View {
    var stripe: CGFloat = 17

    var body: some View {
        Canvas { ctx, size in
            ctx.fill(Path(CGRect(origin: .zero, size: size)), with: .color(.white))
            var x = -size.height
            while x < size.width + size.height {
                var p = Path()
                p.move(to: CGPoint(x: x, y: size.height))
                p.addLine(to: CGPoint(x: x + stripe, y: size.height))
                p.addLine(to: CGPoint(x: x + stripe + size.height, y: 0))
                p.addLine(to: CGPoint(x: x + size.height, y: 0))
                ctx.fill(p, with: .color(Color(hex: "#e8202f")))
                x += stripe * 2
            }
        }
    }
}

/// Falling snow over everything, like effects.js: 110 flakes in one Canvas at 30 fps. Each
/// flake's position is a function of the time, so nothing is stored per frame.
struct SnowView: View {
    private struct Flake { var x, y, r, v, drift, a: Double }
    private static let flakes: [Flake] = {
        var g = SystemRandomNumberGenerator()
        return (0..<110).map { _ in
            Flake(x: .random(in: 0...1920, using: &g), y: .random(in: 0...1095, using: &g),
                  r: (0.8 + .random(in: 0...2.6, using: &g)) * 1.4, v: 18 + .random(in: 0...42, using: &g),
                  drift: .random(in: 0...(2 * .pi), using: &g), a: 0.35 + .random(in: 0...0.55, using: &g))
        }
    }()

    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 30)) { tl in
            let t = tl.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 100_000)
            Canvas { ctx, size in
                for f in Self.flakes {
                    let y = (f.y + f.v * t).truncatingRemainder(dividingBy: 1095) - 10
                    let x = f.x + sin(f.drift + t * 0.8) * 12
                    ctx.opacity = f.a
                    ctx.fill(Path(ellipseIn: CGRect(x: x - f.r, y: y - f.r, width: f.r * 2, height: f.r * 2)),
                             with: .color(.white))
                }
            }
        }
        .allowsHitTesting(false)
        .ignoresSafeArea()
    }
}

/// String lights across the top of the screen: a sagging wire and twinkling bulbs.
struct StringLights: View {
    private static let colors = ["#ff3040", "#ffd23f", "#3ddc84", "#5ab4ff", "#ff8a3d"]
    private let n = 28

    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 15)) { tl in
            Canvas { ctx, size in
                let sag = size.width / CGFloat(n), h: CGFloat = 50
                var wire = Path()
                wire.move(to: CGPoint(x: 0, y: h * 0.18))
                for i in 0..<n {
                    wire.addQuadCurve(to: CGPoint(x: CGFloat(i + 1) * sag, y: h * 0.18),
                                      control: CGPoint(x: (CGFloat(i) + 0.5) * sag, y: h * 0.58))
                }
                ctx.stroke(wire, with: .color(Color(hex: "#20352c")), lineWidth: 3)
                let t = tl.date.timeIntervalSinceReferenceDate
                for i in 0..<n {
                    let period = 1.8 + Double((i * 13) % 10) / 6, delay = Double(i) * 0.37
                    let o = 0.725 + 0.275 * cos(2 * .pi * (t + delay) / period)      // 1 → 0.45 → 1
                    let c = Color(hex: Self.colors[i % Self.colors.count])
                    let center = CGPoint(x: (CGFloat(i) + 0.5) * sag, y: h * 0.42)
                    var bulb = ctx
                    bulb.translateBy(x: center.x, y: center.y)
                    bulb.rotate(by: .degrees(Double((i % 2 == 0 ? -1 : 1) * (6 + (i * 7) % 9))))
                    bulb.opacity = o
                    bulb.addFilter(.shadow(color: c, radius: 9))
                    bulb.fill(Path(ellipseIn: CGRect(x: -8, y: 0, width: 16, height: 25)), with: .color(c))
                    bulb.fill(Path(roundedRect: CGRect(x: -4, y: -5, width: 8, height: 7), cornerRadius: 2),
                              with: .color(Color(hex: "#3a4a44")))
                }
            }
        }
        .frame(height: 50)
        .allowsHitTesting(false)
    }
}

/// The lid's LED ring, as the web TV draws it: 16 dots; off, dim, solid or pulsing.
struct RingView: View {
    let ring: Ring?

    var body: some View {
        let mode = ring?.mode ?? "off"
        let color = mode == "off" ? Color(hex: "#2a1a3e") : Color(hex: ring?.color ?? "#000000")
        TimelineView(.animation(minimumInterval: 1 / 30, paused: mode != "pulse")) { tl in
            let pulse = mode == "pulse" ? 0.6 + 0.4 * cos(2 * .pi * tl.date.timeIntervalSinceReferenceDate) : 1
            ZStack {
                ForEach(0..<16, id: \.self) { i in
                    let a = Double(i) / 16 * 2 * .pi - .pi / 2
                    Circle().fill(color).frame(width: 16, height: 16)
                        .shadow(color: mode == "off" ? .clear : color, radius: 6)
                        .offset(x: cos(a) * 39, y: sin(a) * 39)
                }
            }
            .opacity(mode == "dim" ? 0.3 : pulse)
        }
        .frame(width: 97, height: 97)
    }
}
