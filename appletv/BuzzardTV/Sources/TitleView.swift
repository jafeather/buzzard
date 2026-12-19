import BuzzardKit
import SwiftUI

/// Before the host starts: the logo, the game, four join slots, and QR cards for the host page
/// and for connecting an AI. QR codes are made on the device from `Addresses`.
struct TitleView: View {
    let game: String
    let joined: [Player]
    let everyone: [Player]
    let addresses: Addresses

    var body: some View {
        ZStack(alignment: .bottom) {
            VStack(spacing: 0) {
                Image("Logo").resizable().scaledToFit().frame(width: 760)
                    .shadow(color: .black.opacity(0.45), radius: 0, y: 11)
                Text(game.uppercased()).font(.display(54)).foregroundStyle(Color.gold).inkShadow(5)
                    .lineLimit(2).minimumScaleFactor(0.6).multilineTextAlignment(.center)
                HStack(spacing: 46) {
                    ForEach(everyone) { JoinSlot(player: $0) }
                }
                .padding(.top, 28).padding(.bottom, 15)
                Text(joined.isEmpty ? "Players: press your button to join (nobody pressed = everyone plays)"
                                    : "\(joined.count) playing · the others sit out · press again to drop out")
                    .font(.body(26)).foregroundStyle(Color.soft).padding(.bottom, 17)
                (Text("Press the ") + Text("host button").foregroundColor(.zap) + Text(" to start"))
                    .font(.display(45)).foregroundStyle(Color.cream).inkShadow(3)
                if let h = addresses.hotspot {
                    Text("No Wi-Fi found. On your phone join **\(h.ssid)**"
                         + (h.password.map { " (password **\($0)**)" } ?? "")
                         + ", then open **10.42.0.1/host** to add a network")
                        .font(.body(26)).foregroundStyle(Color.soft).multilineTextAlignment(.center)
                        .padding(.top, 15).frame(maxWidth: 1400)
                }
                Spacer(minLength: 0)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)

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
        .overlay(alignment: .bottomLeading) {
            Image("Mascot").resizable().scaledToFit().frame(height: 300)
                .shadow(color: .black.opacity(0.4), radius: 0, y: 11)
                .padding(.bottom, 250)
        }
    }
}

/// A player's slot: avatar or color dot, name, and "I'M IN!" once they've pressed.
private struct JoinSlot: View {
    let player: Player

    var body: some View {
        VStack(spacing: 9) {
            Avatar(path: player.avatar, color: player.color, size: 97, border: 6)
                .shadow(color: player.joined ? Color(hex: player.color) : .clear, radius: 30)
            Text(player.name).font(.display(28)).foregroundStyle(Color.cream).lineLimit(1)
            Text(player.joined ? "I'M IN!" : "press to join").font(.display(22)).tracking(1.3)
                .foregroundStyle(player.joined ? Color.zap : Color.soft)
        }
        .frame(width: 210)
        .opacity(player.joined ? 1 : 0.45)
        .scaleEffect(player.joined ? 1.08 : 1)
        .animation(.easeOut(duration: 0.3), value: player.joined)
    }
}

private struct QRCard<Lines: View>: View {
    let url: String
    let title: String
    @ViewBuilder var lines: Lines

    var body: some View {
        HStack(spacing: 26) {
            QRCode(text: url).frame(width: 162, height: 162)
            VStack(alignment: .leading, spacing: 4) {
                Text(title).font(.display(28)).tracking(1.1).foregroundStyle(Color.zap).padding(.bottom, 4)
                lines.font(.body(22)).foregroundStyle(Color.cream)
            }
        }
        .padding(15).padding(.trailing, 20)
        .background(Color(hex: "#1a0b2e").opacity(0.9), in: RoundedRectangle(cornerRadius: 22))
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

#Preview("Title, two joined (02)") {
    ZStack {
        StageBackground()
        if let s = Fixtures.load("title-joined") { TVView(frame: TVFrame.from(s)) }
    }
}
#endif
