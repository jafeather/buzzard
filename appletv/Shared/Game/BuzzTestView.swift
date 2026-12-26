import BuzzardKit
import SwiftUI

/// The buzzer test over the whole screen, laid out like the web TV's (static/buzz-test.js).
struct BuzzTestView: View {
    @Environment(\.colors) private var t
    let test: BuzzTest
    /// 0…1; 0 = no sound.
    let volume: Float
    @State private var shown: Int?              // the number on screen, 0 = GO
    @State private var heard: Int?              // the last round counted down here

    var body: some View {
        VStack(spacing: 22) {
            Text(test.round == 0 ? "BUZZER TEST" : "BUZZER TEST · ROUND \(test.round)")
                .font(.display(32)).tracking(3.8).foregroundStyle(t.zap)
            if test.phase == .ready { ready }
            else if test.running { count(shown ?? test.count(left: test.untilGo)) }
            else { results }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .task(id: test.running ? test.round : nil) { await countDown() }
    }

    private var ready: some View {
        VStack(spacing: 34) {
            Text("Are the buzzers fair?").font(.display(97)).foregroundStyle(t.gold).inkShadow(6)
            Text("The TV counts down 3, 2, 1. Press your button when it says GO!\nYou'll see who was first, and how many thousandths of a second behind everyone else was.")
                .font(.body(36)).foregroundStyle(t.cream).lineSpacing(12).multilineTextAlignment(.center)
                .frame(maxWidth: 1400)
            HStack(spacing: 36) {
                ForEach(test.players) { p in
                    Text(p.name).font(.display(34)).foregroundStyle(t.cream).lineLimit(1)
                        .padding(.horizontal, 36).padding(.vertical, 16)
                        .background(t.plum, in: RoundedRectangle(cornerRadius: 15))
                        .overlay(alignment: .top) {
                            UnevenRoundedRectangle(topLeadingRadius: 15, topTrailingRadius: 15)
                                .fill(Color(hex: p.color)).frame(height: 11)
                        }
                }
            }
            Text("Press the host button to start the countdown").font(.display(36)).foregroundStyle(t.soft)
        }
    }

    private func count(_ n: Int) -> some View {
        VStack(spacing: 0) {
            Text(verbatim: n == 0 ? "GO!" : "\(n)").font(.display(500)).foregroundStyle(t.gold).inkShadow(11)
                .lineLimit(1).minimumScaleFactor(0.5)
            Text(n == 0 ? "Press your button!" : "Wait for GO!").font(.display(36)).foregroundStyle(t.soft)
        }
    }

    private var results: some View {
        VStack(spacing: 20) {
            Text(test.headline).font(.display(97)).foregroundStyle(t.gold).inkShadow(6)
                .lineLimit(1).minimumScaleFactor(0.5)
            VStack(spacing: 13) {
                HStack(spacing: 24) {
                    Spacer()
                    Text("Behind first place").frame(width: Row.result, alignment: .trailing)
                    Text("All rounds").frame(width: Row.total, alignment: .trailing)
                }
                .font(.body(22)).foregroundStyle(t.muted).padding(.horizontal, 24)
                ForEach(test.ranked) { Row(p: $0, scale: test.barScale) }
            }
            Text(test.verdictText).font(.display(35)).multilineTextAlignment(.center)
                .foregroundStyle(test.verdict.kind == "slow" ? t.coral : test.verdict.kind == "even" ? t.zap : t.soft)
            Text("Host button: next round").font(.body(25)).foregroundStyle(t.muted)
        }
    }

    /// Follows the hub's countdown with a beep for each number, then the winner's sound at the end.
    private func countDown() async {
        guard test.running else {
            if heard == test.round, test.phase == .result { play(test.winner == nil ? "early" : "buzz", test.winner) }
            heard = nil
            return
        }
        let go = Date().addingTimeInterval(test.untilGo)
        heard = test.round
        shown = nil
        while !Task.isCancelled {
            let left = go.timeIntervalSinceNow, n = test.count(left: left)
            if n != shown {
                shown = n
                if left > -0.5 { play(n == 0 ? "test_go" : "test_count") }
            }
            if n == 0 { return }
            try? await Task.sleep(for: .seconds(max(0.002, left - Double(n - 1))))
        }
    }

    private func play(_ type: String, _ player: String? = nil) {
        #if os(tvOS)                            // an iPad next to the TV would beep along, a little late
        if volume > 0 { SoundBank.shared.play(.init(type: type, player: player, theme: "classic", volume: volume)) }
        #endif
    }

    private struct Row: View {
        static let result: CGFloat = 290, total: CGFloat = 260
        @Environment(\.colors) private var t
        let p: BuzzTest.Entry
        let scale: Double

        var body: some View {
            let first = p.place == 1, color = Color(hex: p.color)
            HStack(spacing: 24) {
                Text(verbatim: p.place.map(String.init) ?? "–").font(.display(54)).foregroundStyle(t.gold).frame(width: 54)
                Avatar(path: p.avatar, color: p.color, size: 76)
                Text(p.name).font(.display(43)).foregroundStyle(t.cream).lineLimit(1).minimumScaleFactor(0.6)
                    .frame(width: 270, alignment: .leading)
                GeometryReader { g in
                    if let behind = p.behindMs {
                        UnevenRoundedRectangle(bottomTrailingRadius: 13, topTrailingRadius: 13).fill(color)
                            .frame(width: max(8, g.size.width * behind / scale))
                    }
                }
                .frame(height: 26)
                VStack(alignment: .trailing, spacing: 0) {
                    Text(p.result).font(.display(44)).foregroundStyle(t.cream)
                    if !p.detail.isEmpty { Text(p.detail).font(.body(22)).foregroundStyle(t.soft) }
                }
                .lineLimit(1).frame(width: Self.result, alignment: .trailing)
                VStack(alignment: .trailing, spacing: 0) {
                    Text(p.wins).font(.display(30))
                    Text(p.usually).font(.body(22))
                }
                .foregroundStyle(t.soft).lineLimit(1).frame(width: Self.total, alignment: .trailing)
            }
            .padding(.horizontal, 24)
            .frame(height: 112)
            .background(first ? t.plum2 : t.plum)
            .overlay(alignment: .leading) { color.frame(width: 18) }
            .clipShape(RoundedRectangle(cornerRadius: 15))
            .overlay(RoundedRectangle(cornerRadius: 15).strokeBorder(first ? t.gold : Color.ink, lineWidth: 4))
            .opacity(p.place == nil ? 0.55 : 1)
        }
    }
}

/// Who buzzed when, on the top edge of a player's card: "1ST", "+84 ms", "TOO EARLY".
struct BuzzTags: View {
    @Environment(\.colors) private var t
    let tags: [Buzz.Tag]

    var body: some View {
        HStack(spacing: 8) {
            ForEach(tags, id: \.text) { tag in
                Text(verbatim: tag.text).font(.display(27)).lineLimit(1).fixedSize()
                    .foregroundStyle(tag.kind == .first ? Color.ink : tag.kind == .foul ? .white : t.cream)
                    .padding(.horizontal, 17).padding(.vertical, 5)
                    .background(tag.kind == .first ? t.gold : tag.kind == .foul ? Color(hex: "#d3262f") : Color.ink, in: Capsule())
                    .overlay(Capsule().strokeBorder(tag.kind == .first ? Color.ink : tag.kind == .foul ? .white : t.cream, lineWidth: 3))
            }
        }
    }
}

#if DEBUG
#Preview("Buzzer test result (28)") {
    ZStack {
        StageBackground()
        if let s = Fixtures.load("buzz-test-result") { TVView(frame: TVFrame.from(s)) }
    }
}

#Preview("Who buzzed when (29)") {
    ZStack {
        StageBackground()
        if let s = Fixtures.load("buzz-times") { TVView(frame: TVFrame.from(s)) }
    }
}
#endif
