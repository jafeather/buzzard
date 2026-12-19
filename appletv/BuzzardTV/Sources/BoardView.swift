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
            .foregroundStyle(t.cream)
            .multilineTextAlignment(.center)
            .lineLimit(3)
            .minimumScaleFactor(0.5)
            .padding(10)
            .padding(.top, p.snowCaps ? 14 : 0)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .cellBox(fill: AnyShapeStyle(LinearGradient(colors: [Color(hex: p.category.0), Color(hex: p.category.1)],
                                                        startPoint: .top, endPoint: .bottom)),
                     raised: true)
            .overlay(alignment: .top) { if p.snowCaps { SnowCap() } }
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
                .modifier(ValueInk(firm: p.gifts))
                .lineLimit(1)
                .minimumScaleFactor(0.5)
                .padding(.horizontal, 8)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background { if p.gifts { Ribbon() } }
                .cellBox(fill: AnyShapeStyle(LinearGradient(colors: [Color(hex: top), Color(hex: bottom)],
                                                            startPoint: .top, endPoint: .bottom)),
                         raised: true)
                .overlay(alignment: .top) { if p.gifts { Bow().offset(y: -12) } }
        }
    }
}

/// Gold numbers: a drop shadow, plus a firm outline on gifts so they stand clear of the ribbon.
private struct ValueInk: ViewModifier {
    let firm: Bool
    func body(content: Content) -> some View {
        if firm { content.inkOutline(1.6, drop: 4) } else { content.inkShadow() }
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
