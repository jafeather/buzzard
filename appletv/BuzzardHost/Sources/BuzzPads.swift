import BuzzardKit
import SwiftUI

/// Buzz pads for a board game without the Buzzard's buttons: each player's color at the edge of the iPad, two
/// on each side, so everyone has their own corner. They light up when buzzing opens; the first touch wins.
struct BuzzPads<Content: View>: View {
    let game: GameState
    let on: Bool
    @ViewBuilder let content: Content

    var body: some View {
        let playing = game.players.filter(\.playing), half = (playing.count + 1) / 2
        HStack(spacing: 10) {
            if on { side(Array(playing.prefix(half))) }
            content
            if on { side(Array(playing.dropFirst(half))) }
        }
        // Four hands at the edges: a second swipe is needed for the home bar and the like.
        .defersSystemGestures(on: on ? .all : [])
    }

    private func side(_ players: [Player]) -> some View {
        VStack(spacing: 14) {
            ForEach(players) { BuzzPad(game: game, player: $0) }
        }
        .frame(width: 104)
    }
}

extension BuzzPads where Content == EmptyView {
    /// While there are clues to play, so that nothing moves between them.
    static func useful(_ g: GameState) -> Bool {
        guard g.ladder == nil, g.started else { return false }
        switch g.phase {
        case .board, .reading, .open, .answering, .reveal, .ddWager: return true
        default: return false
        }
    }
}

private struct BuzzPad: View {
    let game: GameState
    let player: Player
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t
    @State private var early = false

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: 26), color = Color(hex: player.color)
        let lit = game.phase == .open && !player.excluded, winner = game.phase == .answering && game.winner == player.id
        shape.fill(color)
            .opacity(lit || winner ? 1 : 0.28)
            .overlay {
                VStack(spacing: 10) {
                    Avatar(path: player.avatar, color: player.color, size: 58, border: 3, borderColor: .ink)
                    Text(early ? "Too early!" : player.name).font(.lilita(18)).lineLimit(2).minimumScaleFactor(0.6)
                        .multilineTextAlignment(.center).foregroundStyle(lit || winner ? textOn(player.color) : t.cream)
                }
                .padding(6)
            }
            .overlay(shape.strokeBorder(winner ? t.cream : lit ? t.gold : .ink, lineWidth: lit || winner ? 6 : 3))
            .shadow(color: lit || winner ? color : .clear, radius: 22)
            .scaleEffect(winner ? 1.06 : 1)
            .animation(.easeOut(duration: 0.12), value: lit)
            .animation(.easeOut(duration: 0.2), value: winner)
            .dynamicTypeSize(...DynamicTypeSize.xLarge)
            .overlay { TouchDown(label: "\(player.name)'s buzz pad\(lit ? ", lit" : "")", id: "pad-\(player.id)") { session.press(player.id, at: $0) } }
            .onChange(of: game.event) { _, e in
                guard e?.type == "early", e?.player == player.id else { return }
                early = true
                Task { try? await Task.sleep(for: .seconds(0.8)); early = false }
            }
    }
}

/// Reports a finger the moment it comes down, with the touch's own time. A SwiftUI button waits for
/// the finger to go up again, and gestures can wait for each other.
private struct TouchDown: UIViewRepresentable {
    let label: String
    let id: String
    let action: (TimeInterval) -> Void

    func makeUIView(context: Context) -> Pad { Pad() }

    func updateUIView(_ v: Pad, context: Context) {
        v.action = action
        v.accessibilityLabel = label
        v.accessibilityIdentifier = id
    }

    final class Pad: UIView {
        var action: ((TimeInterval) -> Void)?

        override init(frame: CGRect) {
            super.init(frame: frame)
            isAccessibilityElement = true
            accessibilityTraits = .button
        }

        required init?(coder: NSCoder) { nil }

        override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
            if let first = touches.map(\.timestamp).min() { action?(first) }
        }

        override func accessibilityActivate() -> Bool {
            action?(ProcessInfo.processInfo.systemUptime)
            return true
        }
    }
}
