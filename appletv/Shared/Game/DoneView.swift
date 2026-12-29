import BuzzardKit
import SwiftUI

/// Game over: the mascot, the Final response, the winner message, a podium by score and, if
/// the hub has history, the all-time table. Between two rounds of a multi-round game, what comes next.
struct DoneView: View {
    @Environment(\.colors) private var t
    let standings: [Player]
    let winners: [Player]
    let finalResponse: String?
    let message: String
    let leaderboard: [LeaderRow]
    var match: MatchState?
    @Environment(\.touch) private var touch

    var body: some View {
        VStack(spacing: 0) {
            ThemeImage(kind: .mascot).frame(height: 190)
                .shadow(color: .black.opacity(0.4), radius: 0, y: 11)
            Text(match?.overText?.uppercased() ?? "GAME OVER").font(.display(32)).tracking(3.8).foregroundStyle(t.zap).padding(.vertical, 14)
            if let finalResponse, !finalResponse.isEmpty {
                Text(finalResponse).font(.display(50)).foregroundStyle(t.gold).inkShadow().padding(.bottom, 14)
            }
            Text(message).font(.display(90)).foregroundStyle(t.gold).inkOutline(4, drop: 7)
                .lineLimit(1).minimumScaleFactor(0.5)
            HStack(alignment: .bottom, spacing: 38) {
                ForEach(standings) { p in
                    VStack(spacing: 6) {
                        if p.avatar != nil { Avatar(path: p.avatar, color: p.color, size: 97, borderColor: .ink) }
                        Text(p.name).font(.display(32)).foregroundStyle(t.soft)
                        Text(Money.format(p.score)).font(.display(54))
                            .foregroundStyle(p.score < 0 ? t.coral : t.cream)
                    }
                    .padding(.vertical, 17).padding(.horizontal, 50)
                    .background(t.plum, in: RoundedRectangle(cornerRadius: 15))
                    .overlay(alignment: .top) {
                        UnevenRoundedRectangle(topLeadingRadius: 15, topTrailingRadius: 15)
                            .fill(Color(hex: p.color)).frame(height: 11)
                    }
                    .overlay(RoundedRectangle(cornerRadius: 15).strokeBorder(Color.ink, lineWidth: 4))
                    .background(RoundedRectangle(cornerRadius: 15).fill(Color.ink).offset(y: 6))
                    .scaleEffect(winners.contains(p) ? 1.08 : 1, anchor: .bottom)
                }
            }
            .padding(.top, 22)
            if let next = match?.nextText {
                Text(next).font(.display(50)).foregroundStyle(t.gold).inkShadow().padding(.top, 40)
                    .lineLimit(1).minimumScaleFactor(0.6)
                if touch == nil {                          // on an iPad, there's a button below
                    Text("Press the host button to go on").font(.body(26)).foregroundStyle(t.soft).padding(.top, 14)
                }
            }
            if !leaderboard.isEmpty {
                AllTime(rows: leaderboard).padding(.top, 26)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

private struct AllTime: View {
    @Environment(\.colors) private var t
    let rows: [LeaderRow]

    var body: some View {
        Grid(alignment: .leading, horizontalSpacing: 44, verticalSpacing: 6) {
            GridRow {
                ForEach(["ALL-TIME", "WINS", "BEST", "GAMES"], id: \.self) {
                    Text($0).font(.display(22)).tracking(2.2).foregroundStyle(t.zap)
                }
            }
            ForEach(rows.indices, id: \.self) { i in
                let r = rows[i]
                GridRow {
                    HStack(spacing: 12) {
                        if r.avatar != nil { Avatar(path: r.avatar, color: "#514083", size: 37, border: 0) }
                        Text(r.name)
                    }
                    Text("\(r.wins)")
                    Text(Money.format(r.best))
                    Text("\(r.games)")
                }
                .font(.body(27)).foregroundStyle(t.cream)
            }
        }
    }
}

#if DEBUG
#Preview("Round over (33)") {
    ZStack {
        StageBackground()
        if let s = Fixtures.load("match-round-over") { TVView(frame: TVFrame.from(s)) }
    }
}

#Preview("Game over (14)") {
    ZStack {
        StageBackground()
        if let s = Fixtures.load("done") { TVView(frame: TVFrame.from(s)) }
    }
}
#endif
