import BuzzardKit
import SwiftUI

/// The board, like the web TV's #board: category names across the top, a value per clue below,
/// used clues left as dark empty cells. It fills the TV safe area at 1920×1080.
struct BoardView: View {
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
                                    ValueCell(cell: cell, height: unit)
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
    let name: String

    var body: some View {
        Text(name.uppercased())
            .font(.display(34))
            .foregroundStyle(Color.cream)
            .multilineTextAlignment(.center)
            .lineLimit(3)
            .minimumScaleFactor(0.5)
            .padding(10)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .cellBox(fill: AnyShapeStyle(Color.plum2), raised: true)
    }
}

private struct ValueCell: View {
    let cell: Cell
    let height: CGFloat

    var body: some View {
        if cell.used {
            Color.clear.cellBox(fill: AnyShapeStyle(Color.usedCell), border: .usedCell, raised: false)
        } else {
            Text(verbatim: "$\(cell.value)")
                .font(.display(min(72, height * 0.55)))
                .foregroundStyle(Color.gold)
                .inkShadow()
                .lineLimit(1)
                .minimumScaleFactor(0.5)
                .padding(.horizontal, 8)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .cellBox(fill: AnyShapeStyle(LinearGradient(colors: [.wing, Color(hex: "#3b2c6b")],
                                                            startPoint: .top, endPoint: .bottom)),
                         raised: true)
        }
    }
}

/// "Emma picks", in the picker's color, under the board.
private struct PickerTag: View {
    let player: Player

    var body: some View {
        let color = Color(hex: player.color)
        Text("\(player.name) picks")
            .font(.display(30))
            .foregroundStyle(Self.textOn(player.color))
            .padding(.horizontal, 26)
            .padding(.vertical, 6)
            .background(color, in: RoundedRectangle(cornerRadius: 11))
            .overlay(RoundedRectangle(cornerRadius: 11).stroke(Color.ink, lineWidth: 3))
    }

    /// Dark text on light player colors (yellow), light text otherwise, like the web's textOn().
    static func textOn(_ hex: String) -> Color {
        let s = hex.hasPrefix("#") ? String(hex.dropFirst()) : hex
        guard s.count == 6, let v = UInt32(s, radix: 16) else { return .cream }
        let lum = 0.299 * Double(v >> 16 & 0xff) + 0.587 * Double(v >> 8 & 0xff) + 0.114 * Double(v & 0xff)
        return lum > 160 ? .ink : .white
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
