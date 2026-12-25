import BuzzardKit
import SwiftUI

/// The board, like the web TV's #board: category names across the top, a value per clue below,
/// used clues left as dark empty cells. It fills the TV safe area at 1920×1080.
struct BoardView: View {
    @Environment(\.colors) private var t
    let categories: [BuzzardKit.Category]
    let picker: Player?

    private let gap: CGFloat = 10

    var body: some View {
        GeometryReader { geo in
            let rows = categories.map(\.clues.count).max() ?? 0
            let columns = max(categories.count, 1)
            let tag: CGFloat = picker == nil ? 0 : 52
            let width = (geo.size.width - gap * CGFloat(columns - 1)) / CGFloat(columns)
            // Rows share the height; the category row is 1.35× a value row, as on the web.
            let unit = (geo.size.height - tag - gap * CGFloat(rows)) / (1.35 + CGFloat(rows))

            VStack(alignment: .leading, spacing: gap) {
                HStack(spacing: gap) {
                    ForEach(categories.indices, id: \.self) { c in
                        CategoryCell(name: categories[c].name)
                            .frame(width: width, height: unit * 1.35)
                    }
                }
                ForEach(0..<rows, id: \.self) { r in
                    HStack(spacing: gap) {
                        ForEach(categories.indices, id: \.self) { c in
                            Group {
                                if let cell = categories[c].clues[safe: r] {
                                    ValueCell(cell: cell, height: unit,
                                              alt: Palette.altCell(column: c, row: r, columns: columns))
                                        .tappable(cell.used ? nil : .pick(c, r), id: "board-\(c)-\(r)",
                                                  label: "\(categories[c].name), \(cell.value)")
                                } else {
                                    Color.clear
                                }
                            }
                            .frame(width: width, height: unit)
                        }
                    }
                }
                if let picker {
                    PickerTag(player: picker).frame(height: tag - gap, alignment: .bottom)
                }
            }
        }
    }
}

private struct CategoryCell: View {
    @Environment(\.colors) private var t
    let name: String

    var body: some View {
        let p = t.palette
        Text(name.uppercased())
            .font(.display(34))
            .foregroundStyle(p.categoryText.map { Color(hex: $0) } ?? t.cream)
            .multilineTextAlignment(.center)
            .lineLimit(3)
            .minimumScaleFactor(0.5)
            .padding(10)
            .padding(.top, p.snowCaps ? 14 : p.flecks || p.trim != nil ? 7 : 0)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .cellBox(fill: AnyShapeStyle(LinearGradient(stops: stops(p), startPoint: .top, endPoint: .bottom)),
                     raised: true)
            .overlay { if let trim = p.trim { TrimView(trim: trim) } }
            .overlay(alignment: .top) { if p.flecks { Flecks() } }
            .overlay(alignment: .top) { if p.snowCaps { SnowCap() } }
    }

    private func stops(_ p: Palette) -> [Gradient.Stop] {
        [.init(color: Color(hex: p.category.0), location: 0)]
            + (p.categoryMiddle.map { [.init(color: Color(hex: $0), location: 0.55)] } ?? [])
            + [.init(color: Color(hex: p.category.1), location: 1)]
    }
}

/// New Year's: a strip of confetti flecks along the top of a category.
private struct Flecks: View {
    @Environment(\.colors) private var t

    var body: some View {
        Canvas { ctx, size in
            for (i, color) in [t.coral, t.zap, t.plum2].enumerated() {
                for x in stride(from: 14 + CGFloat(i) * 9.7, to: size.width - 4, by: 28) {
                    ctx.fill(Path(ellipseIn: CGRect(x: x - 2.7, y: size.height / 2 - 2.7, width: 5.4, height: 5.4)),
                             with: .color(color))
                }
            }
        }
        .frame(height: 9)
        .padding(.horizontal, 6)
        .offset(y: 8)
    }
}

/// Christmas: snow piled on a category board, with little drips below it.
private struct SnowCap: View {
    var body: some View {
        let snow = Color(hex: "#f6fbff")
        VStack(spacing: -6) {
            UnevenRoundedRectangle(topLeadingRadius: 15, bottomLeadingRadius: 6, bottomTrailingRadius: 6,
                                   topTrailingRadius: 15)
                .fill(snow).frame(height: 24)
                .shadow(color: Color(hex: "#b9d2ea"), radius: 0, y: 4)
            GeometryReader { g in
                HStack(spacing: 26) {
                    ForEach(0..<Int(g.size.width / 33), id: \.self) { _ in Circle().fill(snow).frame(width: 14, height: 14) }
                }
                .frame(maxWidth: .infinity)
            }
            .frame(height: 14)
        }
        .padding(.horizontal, -5)
        .offset(y: -10)
    }
}

private struct ValueCell: View {
    @Environment(\.colors) private var t
    let cell: Cell
    let height: CGFloat
    /// Christmas gifts alternate red and green.
    let alt: Bool

    var body: some View {
        let p = t.palette
        if cell.used {
            Color.clear.cellBox(fill: AnyShapeStyle(t.usedCell), border: t.usedCell, raised: false)
        } else {
            let (top, bottom) = alt && p.gifts ? (p.altCell ?? p.cell) : p.cell
            Text(verbatim: "$\(cell.value)")
                .font(.display(min(72, height * 0.55)))
                .foregroundStyle(t.gold)
                .modifier(ValueInk(firm: p.gifts || p.goldFrame || p.frame != nil))
                .lineLimit(1)
                .minimumScaleFactor(0.5)
                .padding(.horizontal, 8)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background { if p.gifts { Ribbon() } else if p.goldFrame { Sheen() } }
                .cellBox(fill: AnyShapeStyle(LinearGradient(colors: [Color(hex: top), Color(hex: bottom)],
                                                            startPoint: .top, endPoint: .bottom)),
                         raised: true)
                .overlay { if p.goldFrame { GoldFrame() } }
                .overlay { if let f = p.frame { TileFrame(outer: Color(hex: f.0), inner: Color(hex: f.1).opacity(f.2)) } }
                .overlay { if p.candyCorners { CandyCorners() } }
                .overlay(alignment: .top) { if p.gifts { Bow().offset(y: -12) } }
        }
    }
}

/// Gold numbers: a drop shadow, plus a firm outline on gifts and gold-framed tiles.
private struct ValueInk: ViewModifier {
    let firm: Bool
    func body(content: Content) -> some View {
        if firm { content.inkOutline(1.6, drop: 4) } else { content.inkShadow() }
    }
}

/// New Year's: a soft diagonal sheen across a tile.
private struct Sheen: View {
    var body: some View {
        LinearGradient(stops: [.init(color: .clear, location: 0.38), .init(color: .white.opacity(0.08), location: 0.44),
                               .init(color: .clear, location: 0.52)],
                       startPoint: UnitPoint(x: 0, y: -0.04), endPoint: UnitPoint(x: 1, y: 1.04))
    }
}

/// New Year's: a gold foil line just inside a tile's outline, with a fainter one inside it.
private struct GoldFrame: View {
    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 9).strokeBorder(Color(hex: "#b8862a"), lineWidth: 4).padding(4)
            RoundedRectangle(cornerRadius: 5).strokeBorder(Color(hex: "#ffd35a").opacity(0.33), lineWidth: 2.5).padding(8)
        }
    }
}

/// The seasonal themes: a colored line just inside a tile's outline, with a fainter one inside it.
private struct TileFrame: View {
    let outer, inner: Color
    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 9).strokeBorder(outer, lineWidth: 4).padding(4)
            RoundedRectangle(cornerRadius: 4).strokeBorder(inner, lineWidth: 2).padding(10)
        }
    }
}

/// Birthdays: candy stripes over a tile's top left and bottom right corners.
private struct CandyCorners: View {
    var body: some View {
        Stripes(colors: ("#ff5c9a", "#fff6e7"), stripe: 8)
            .mask {
                GeometryReader { g in
                    let w = g.size.width, h = g.size.height, c: CGFloat = 26
                    Path { p in
                        p.addLines([CGPoint(x: 0, y: 0), CGPoint(x: c, y: 0), CGPoint(x: 0, y: c)])
                        p.closeSubpath()
                        p.addLines([CGPoint(x: w, y: h), CGPoint(x: w - c, y: h), CGPoint(x: w, y: h - c)])
                        p.closeSubpath()
                    }
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: 9))
            .padding(4)
    }
}

/// The seasonal themes' decoration along the top of a category (each theme.css's `.cat::before`).
private struct TrimView: View {
    let trim: Palette.Trim
    @Environment(\.art) private var art

    var body: some View {
        let picture = art?.bits.first.map { Image(uiImage: $0) }
        Canvas { ctx, size in
            let w = size.width
            func fill(_ rect: CGRect, _ hex: String) { ctx.fill(Path(rect), with: .color(Color(hex: hex))) }
            func triangle(_ a: CGPoint, _ b: CGPoint, _ c: CGPoint, _ hex: String) {
                var p = Path()
                p.addLines([a, b, c])
                p.closeSubpath()
                ctx.fill(p, with: .color(Color(hex: hex)))
            }
            switch trim {
            case let .corners(hex):
                for (c, color) in [(32.0, "#8e1a45"), (26.0, hex)] {
                    triangle(.zero, CGPoint(x: c, y: 0), CGPoint(x: 0, y: c), color)
                    triangle(CGPoint(x: w, y: 0), CGPoint(x: w - c, y: 0), CGPoint(x: w, y: c), color)
                }
            case let .stripe(colors, step):
                for (i, x) in stride(from: 0, to: w, by: step).enumerated() {
                    fill(CGRect(x: x, y: 0, width: step + 0.5, height: 11), colors[i % colors.count])
                }
            case let .sprinkles(colors):
                for (i, x) in stride(from: 8, to: w - 14, by: 15).enumerated() {
                    fill(CGRect(x: x, y: 6, width: 10, height: 8), colors[i % colors.count])
                }
            case let .scallops(hex, step):
                let r = step * 0.46, height = min(r, 14)
                for x in stride(from: step / 2, to: w + step, by: step) {
                    ctx.fill(Path(ellipseIn: CGRect(x: x - r, y: -height, width: r * 2, height: height * 2)), with: .color(Color(hex: hex)))
                }
            case .web:
                var p = Path()                                   // three threads, and arcs between them
                for end in [CGPoint(x: 52, y: 9), CGPoint(x: 40, y: 30), CGPoint(x: 9, y: 52)] {
                    p.move(to: .zero)
                    p.addLine(to: end)
                }
                for k in [0.33, 0.64, 0.92] {
                    p.move(to: CGPoint(x: 52 * k, y: 9 * k))
                    p.addQuadCurve(to: CGPoint(x: 40 * k, y: 30 * k), control: CGPoint(x: 41 * k, y: 18 * k))
                    p.addQuadCurve(to: CGPoint(x: 9 * k, y: 52 * k), control: CGPoint(x: 22 * k, y: 36 * k))
                }
                ctx.stroke(p, with: .color(Color(hex: "#1d1021").opacity(0.6)), lineWidth: 1.7)
            case let .pictures(plaid):
                if plaid {
                    for x in stride(from: 0, to: w, by: 30) {
                        fill(CGRect(x: x, y: 0, width: 11, height: 10), "#a8431f")
                        fill(CGRect(x: x + 11, y: 0, width: 4, height: 10), "#e9a13b")
                        fill(CGRect(x: x + 15, y: 0, width: 11, height: 10), "#7a1f3d")
                        fill(CGRect(x: x + 26, y: 0, width: 4, height: 10), "#e9a13b")
                    }
                }
                if let picture {
                    let y: CGFloat = plaid ? 12 : 5
                    ctx.draw(picture, in: CGRect(x: 5, y: y, width: 30, height: 30))
                    ctx.draw(picture, in: CGRect(x: w - 35, y: y, width: 30, height: 30))
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 9))
        .padding(4)
    }
}

/// A gift's ribbon: a pale vertical band down the middle.
private struct Ribbon: View {
    var body: some View {
        GeometryReader { g in
            Rectangle().fill(.white.opacity(0.25)).frame(width: g.size.width * 0.07)
                .frame(maxWidth: .infinity)
        }
    }
}

/// A gift's bow: two loops and a knot.
private struct Bow: View {
    var body: some View {
        let loop = Color(hex: "#f4f7fb")
        ZStack {
            HStack(spacing: 6) {
                Ellipse().fill(loop).frame(width: 24, height: 24)
                Ellipse().fill(loop).frame(width: 24, height: 24)
            }
            Circle().fill(Color(hex: "#aebccc")).frame(width: 12, height: 12)
        }
        .shadow(color: .ink, radius: 0, y: 3)
    }
}

/// "Emma picks", in the picker's color, under the board.
private struct PickerTag: View {
    let player: Player

    var body: some View {
        let color = Color(hex: player.color)
        Text("\(player.name) picks")
            .font(.display(30))
            .foregroundStyle(textOn(player.color))
            .padding(.horizontal, 26)
            .padding(.vertical, 6)
            .background(color, in: RoundedRectangle(cornerRadius: 11))
            .overlay(RoundedRectangle(cornerRadius: 11).stroke(Color.ink, lineWidth: 3))
    }
}

private extension View {
    /// The web's .cell: rounded, a thick ink outline and a solid drop shadow below.
    func cellBox(fill: AnyShapeStyle, border: Color = .ink, raised: Bool) -> some View {
        let shape = RoundedRectangle(cornerRadius: 13)
        return background(fill, in: shape)
            .overlay(shape.strokeBorder(border, lineWidth: 4))
            .background(shape.fill(raised ? Color.ink : .clear).offset(y: 6))
    }
}

private extension Array {
    subscript(safe i: Int) -> Element? { indices.contains(i) ? self[i] : nil }
}

#if DEBUG
#Preview("Board (fixture 03)") {
    ZStack {
        StageBackground()
        if case let .board(categories, picker) = Fixtures.screen("board") {
            BoardView(categories: categories, picker: picker)
        }
    }
}

#Preview("Board, some used (fixture 11)") {
    // After the Daily Double: the hub is back on the board with clues used.
    ZStack {
        StageBackground()
        if let s = Fixtures.load("daily-double-correct") {
            BoardView(categories: s.game.categories, picker: s.game.player(s.game.picker))
        }
    }
}
#endif
