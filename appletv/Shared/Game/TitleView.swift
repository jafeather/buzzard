import BuzzardKit
import SwiftUI

/// Before the host starts: the logo, the game, four join slots, and QR cards for the host page
/// and for connecting an AI. QR codes are made on the device from `Addresses`.
struct TitleView: View {
    @Environment(\.colors) private var t
    @Environment(\.touch) private var touch
    @Environment(\.noButtons) private var noButtons
    let game: String
    let joined: [Player]
    let everyone: [Player]
    let addresses: Addresses
    /// Set for a quiz ladder: one player takes the hot seat.
    var ladderLevels: Int?
    /// Set for a round of a multi-round game: the scores so far, and one player hosts.
    var match: MatchState?

    private var hint: String {
        if ladderLevels != nil {
            return joined.first.map { "\($0.name) plays, everyone else can help when asked" }
                ?? (noButtons ? "Who's playing? Tap your picture to take the hot seat"
                              : "Who's playing? Press your button\(orTap) to take the hot seat")
        }
        if noButtons {
            return joined.isEmpty ? "Players: tap your picture to join (nobody tapped = everyone plays)"
                                  : "\(joined.count) playing · the others sit out · tap again to drop out"
        }
        return joined.isEmpty ? "Players: press your button\(orTap) to join (nobody pressed = everyone plays)"
                              : "\(joined.count) playing · the others sit out · press\(touch == nil ? "" : " or tap") again to drop out"
    }

    private var orTap: String { touch == nil ? "" : " or tap your picture" }

    var body: some View {
        ZStack(alignment: .bottom) {
            VStack(spacing: 0) {
                if touch != nil { Spacer(minLength: 0) }   // centered, with no cards below
                ThemeImage(kind: .logo).frame(width: match == nil ? 760 : 560)     // room for the round and the scores
                    .shadow(color: .black.opacity(0.45), radius: 0, y: 11)
                if let banner = t.palette.banner {
                    Text(banner).font(.display(25)).tracking(8)
                        .foregroundStyle(t.palette.bannerColor.map { Color(hex: $0) } ?? t.zap).padding(.top, 2)
                }
                Text(game.uppercased()).font(.display(54)).foregroundStyle(t.gold).inkShadow(5)
                    .lineLimit(2).minimumScaleFactor(0.6).multilineTextAlignment(.center)
                if let match {
                    Text(match.titleLine).font(.display(32)).foregroundStyle(t.zap).padding(.top, 8)
                        .lineLimit(1).minimumScaleFactor(0.6)
                }
                if let n = ladderLevels {
                    Text("\(n) questions · 3 lifelines · climb to $1,000,000")
                        .font(.display(32)).foregroundStyle(t.zap).padding(.top, 8)
                }
                HStack(spacing: 46) {
                    ForEach(everyone) { JoinSlot(player: $0, inText: ladderLevels == nil ? "I'M IN!" : "IN THE HOT SEAT",
                                                 outText: "\(touch == nil ? "press" : noButtons ? "tap" : "press or tap") to " + (ladderLevels == nil ? "join" : joined.isEmpty ? "play" : "take over"),
                                                 score: (match?.round ?? 1) > 1 && $0.standing ? $0.score : nil)
                        .tappable($0.hosting ? nil : .seat($0.id), id: "seat-\($0.id)",
                                  label: "\($0.name), \($0.hosting ? "hosts this round" : $0.joined ? "in" : "not in yet")") }
                }
                .padding(.top, 28).padding(.bottom, 15)
                Text(hint)
                    .font(.body(26)).foregroundStyle(t.soft).padding(.bottom, 17)
                if touch == nil {                          // on an iPad, there's a Start button below
                    (Text("Press the ") + Text("host button").foregroundColor(t.zap) + Text(" to start"))
                        .font(.display(45)).foregroundStyle(t.cream).inkShadow(3)
                }
                if let h = addresses.hotspot {
                    Text("No Wi-Fi found. On your phone join **\(h.ssid)**"
                         + (h.password.map { " (password **\($0)**)" } ?? "")
                         + ", then open **10.42.0.1/settings** to add a network")
                        .font(.body(26)).foregroundStyle(t.soft).multilineTextAlignment(.center)
                        .padding(.top, 15).frame(maxWidth: 1400)
                }
                Spacer(minLength: 0)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)

            if touch == nil { cards }
        }
        .overlay(alignment: .bottomLeading) {
            if touch == nil {
                ThemeImage(kind: .mascot).frame(height: 300)
                    .shadow(color: .black.opacity(0.4), radius: 0, y: 11)
                    .padding(.bottom, 250)
            }
        }
    }

    private var cards: some View {
        HStack(alignment: .bottom) {
            if addresses.hotspot == nil {
                QRCard(url: addresses.hostURL, title: "HOST THE GAME") {
                    Text("Scan with your phone, or open")
                    Text("\(addresses.shown)/host").bold()
                    if let ip = addresses.ip { Text("or **\(ip)/host**") }
                }
            }
            Spacer()
            QRCard(url: addresses.connectURL, title: "CONNECT AN AI") {
                Text("Claude, ChatGPT, Grok…: scan, or open")
                Text("\(addresses.shown)/connect").bold()
            }
        }
    }
}

/// A player's slot: avatar or color dot, name, and "I'M IN!" (or the hot seat) once they've pressed.
private struct JoinSlot: View {
    @Environment(\.colors) private var t
    let player: Player
    let inText: String
    let outText: String
    /// What they have from earlier rounds.
    var score: Int?

    var body: some View {
        VStack(spacing: 9) {
            Avatar(path: player.avatar, color: player.color, size: 97, border: 6)
                .shadow(color: player.joined ? Color(hex: player.color) : .clear, radius: 30)
            Text(player.name).font(.display(28)).foregroundStyle(t.cream).lineLimit(1)
            if let score {
                Text(Money.format(score)).font(.display(32)).foregroundStyle(score < 0 ? t.coral : t.gold)
            }
            if player.hosting {
                HostTag()
            } else {
                Text(player.joined ? inText : outText).font(.display(22)).tracking(1.3)
                    .multilineTextAlignment(.center)
                    .foregroundStyle(player.joined ? t.zap : t.soft)
            }
        }
        .frame(width: 210)
        .opacity(player.joined || player.hosting ? 1 : 0.45)
        .scaleEffect(player.joined ? 1.08 : 1)
        .animation(.easeOut(duration: 0.3), value: player.joined)
    }
}

private struct QRCard<Lines: View>: View {
    @Environment(\.colors) private var t
    let url: String
    let title: String
    @ViewBuilder var lines: Lines

    var body: some View {
        HStack(spacing: 26) {
            QRCode(text: url).frame(width: 162, height: 162)
            VStack(alignment: .leading, spacing: 4) {
                Text(title).font(.display(28)).tracking(1.1).foregroundStyle(t.zap).padding(.bottom, 4)
                lines.font(.body(22)).foregroundStyle(t.cream)
            }
        }
        .padding(15).padding(.trailing, 20)
        .background((t.palette.sky.isEmpty ? Color(hex: "#1a0b2e") : t.plum).opacity(0.9), in: RoundedRectangle(cornerRadius: 22))
        .overlay(RoundedRectangle(cornerRadius: 22).strokeBorder(Color.ink, lineWidth: 4))
        .background(RoundedRectangle(cornerRadius: 22).fill(Color.ink).offset(y: 9))
    }
}

#if DEBUG
#Preview("Title (01)") {
    ZStack {
        StageBackground()
        if let s = Fixtures.load("title") { TVView(frame: TVFrame.from(s)) }
    }
}

#Preview("Round 2 of a multi-round game (34)") {
    ZStack {
        StageBackground()
        if let s = Fixtures.load("match-title-2") { TVView(frame: TVFrame.from(s)) }
    }
}

#Preview("Title, two joined (02)") {
    ZStack {
        StageBackground()
        if let s = Fixtures.load("title-joined") { TVView(frame: TVFrame.from(s)) }
    }
}
#endif
