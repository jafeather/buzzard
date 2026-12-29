import BuzzardKit
import SwiftUI

/// One frame of the game, laid out like the web TV: the header (logo, game title, the gold
/// message), the screen in the middle, the scores strip and the address hint. The title screen
/// has the whole TV to itself. A new screen cross-fades in (0.3 s); changes within a screen
/// (a score, who buzzed, the answer) update in place.
struct TVView: View {
    @Environment(\.colors) private var t
    @Environment(\.colorSchemeContrast) private var contrast
    let frame: TVFrame
    /// Draw what's behind and over the game too. An iPad does that itself: there the game is
    /// scaled down and the rest fills the screen.
    var backdrop = true
    @Environment(\.hubBase) private var base
    @Environment(\.touch) private var touch

    var body: some View {
        let addresses = Addresses(network: frame.network, base: base ?? URL(string: "http://buzzard.local")!)
        ZStack {
            if backdrop && frame.onOverlay { OverlayBackground().transition(.opacity) }
            if let test = frame.buzzTest {
                BuzzTestView(test: test, volume: frame.volume).transition(.opacity)
            } else if case let .title(game, joined, everyone) = frame.screen {
                TitleView(game: game, joined: joined, everyone: everyone, addresses: addresses, match: frame.match)
                    .id(frame.key)
                    .transition(.opacity)
            } else if case let .ladderTitle(game, levels, seat, everyone) = frame.screen {
                TitleView(game: game, joined: seat.map { [$0] } ?? [], everyone: everyone, addresses: addresses,
                          ladderLevels: levels)
                    .transition(.opacity)
            } else {
                VStack(spacing: 0) {
                    Header(title: frame.title, message: frame.message, ring: frame.ring)
                        .padding(.top, backdrop && t.palette.lights ? 14 : 0)          // room for the lights
                        .zIndex(1)                         // over the lifeline menu's backdrop
                    middle
                        .padding(.top, 14)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                    if !frame.scores.isEmpty {
                        ScoresStrip(scores: frame.scores).padding(.top, 18)
                    }
                    if touch == nil {
                        Text("Host: **\(addresses.shown)/host**   ·   Connect an AI: **\(addresses.shown)/connect**")
                            .font(.body(19)).foregroundStyle(contrast == .increased ? t.cream : t.muted).padding(.top, 10)
                    }
                }
                .transition(.opacity)
            }
        }
        .overlay { if backdrop { SkyEffects(frame: frame) } }
        .overlay(alignment: .top) {
            if backdrop && t.palette.lights { StringLights().ignoresSafeArea().offset(y: -60) }
        }
        .animation(.easeInOut(duration: 0.3), value: frame.key)
        .animation(.easeInOut(duration: 0.3), value: frame.onOverlay)
    }

    @ViewBuilder private var middle: some View {
        Group {
            switch frame.screen {
            case let .board(categories, picker):
                BoardView(categories: categories, picker: picker)
            case let .clue(category, value, dailyDouble, text, open, deadline, answering, response):
                ClueView(category: category, value: value, dailyDouble: dailyDouble, text: text,
                         open: open, deadline: deadline, answering: answering, response: response,
                         window: frame.buzzWindow, buzzNow: frame.buzzNow)
            case let .dailyDouble(category, player):
                DailyDoubleView(category: category, player: player)
            case let .finalCategory(category):
                OverlayText(top: "Final round", text: category, below: touch == nil ? "Tell the host your wager" : "How much will you risk?")
            case let .finalClue(category, text, timer, seconds, deadline):
                FinalClueView(category: category, text: text, timer: timer, seconds: seconds, deadline: deadline)
            case let .done(standings, winners, finalResponse):
                DoneView(standings: standings, winners: winners, finalResponse: finalResponse,
                         message: frame.message, leaderboard: frame.leaderboard, match: frame.match)
            case let .ladder(q):
                LadderView(q: q)
            case let .ladderDone(result):
                LadderDoneView(result: result, leaderboard: frame.leaderboard)
            case .title, .ladderTitle:
                EmptyView()
            }
        }
        .id(frame.key)
        .transition(.opacity)
    }
}

extension TVFrame {
    /// Everything but the board sits on the dark overlay.
    var onOverlay: Bool {
        if buzzTest != nil { return true }
        return switch screen {
        case .board, .title, .ladderTitle: false
        default: true
        }
    }
}

/// The theme's snow, fireworks or drifting pictures over a 1920×1080 screen.
struct SkyEffects: View {
    let frame: TVFrame
    @Environment(\.colors) private var t
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let title = frame.key.hasPrefix("title")
        ZStack {
            if t.palette.snow { SnowView() }
            if t.palette.fireworks && !reduceMotion { FireworksView(often: title) }
            if !t.palette.fireColors.isEmpty && !reduceMotion { FireworksView(often: title, only: t.palette.fireColors) }
            if !t.palette.sky.isEmpty && !reduceMotion {
                SeasonView(moves: t.palette.sky, title: title, dailyDouble: isDailyDouble)
            }
        }
    }

    private var isDailyDouble: Bool { if case .dailyDouble = frame.screen { true } else { false } }
}

/// Small logo and game title on the left, the host's message in gold across the middle.
private struct Header: View {
    @Environment(\.colors) private var t
    let title: String
    let message: String
    let ring: Ring?
    @Environment(\.noButtons) private var noButtons

    var body: some View {
        ZStack {
            HStack(spacing: 22) {
                ThemeImage(kind: .logo).frame(height: 70)
                Text(title).font(.display(30)).foregroundStyle(t.soft).lineLimit(1)
                Spacer()
                if !noButtons { RingView(ring: ring) }       // the Buzzard's own light
            }
            Text(message).font(.display(42)).foregroundStyle(t.gold).inkShadow()
                .lineLimit(1).minimumScaleFactor(0.6).frame(maxWidth: 1000)
        }
        .frame(height: 76)
    }
}

/// One card per player: avatar, name, score. Dimmed after a wrong answer, raised while answering.
struct ScoresStrip: View {
    @Environment(\.colors) private var t
    let scores: [TVFrame.Score]

    var body: some View {
        HStack(spacing: 26) {
            ForEach(scores) { s in
                HStack(spacing: 18) {
                    if s.player.avatar != nil {
                        Avatar(path: s.player.avatar, color: s.player.color, size: 80)
                    }
                    VStack(spacing: 0) {
                        Text(s.player.name).font(.display(31)).foregroundStyle(t.soft).lineLimit(1)
                        Text(Money.format(s.player.score)).font(.display(50))
                            .foregroundStyle(s.player.score < 0 ? t.coral : t.cream)
                            .contentTransition(.numericText())
                    }
                }
                .padding(.vertical, 10)
                .frame(maxWidth: .infinity)
                .background(t.plum, in: RoundedRectangle(cornerRadius: 15))
                .overlay(alignment: .top) {
                    UnevenRoundedRectangle(topLeadingRadius: 15, topTrailingRadius: 15)
                        .fill(Color(hex: s.player.color)).frame(height: 11)
                }
                .overlay(RoundedRectangle(cornerRadius: 15).strokeBorder(Color.ink, lineWidth: 4))
                .background(RoundedRectangle(cornerRadius: 15).fill(Color.ink).offset(y: 6))
                .overlay(alignment: .bottom) {
                    if let stripes = t.palette.cardStripes {           // a candy cane or streamer under the card
                        GeometryReader { g in
                            Stripes(colors: stripes, stripe: 10)
                                .frame(width: g.size.width * 0.76, height: 10)
                                .clipShape(UnevenRoundedRectangle(bottomLeadingRadius: 6, bottomTrailingRadius: 6))
                                .frame(maxWidth: .infinity)
                        }
                        .frame(height: 10).offset(y: 10)
                    }
                }
                .overlay(alignment: .top) { if s.player.hosting { HostTag().offset(y: -18) } }
                .overlay(alignment: .topTrailing) {
                    if s.player.catchUpMs != 0 { CatchUpBadge(ms: s.player.catchUpMs).offset(x: -15, y: -14) }
                }
                .opacity(s.out ? 0.35 : 1)
                .overlay(alignment: .top) {
                    if let tags = s.player.buzz?.tags { BuzzTags(tags: tags).offset(y: -30) }
                }
                .scaleEffect(s.hot ? 1.04 : 1)
                .offset(y: s.hot ? -11 : 0)
                .animation(.easeOut(duration: 0.2), value: s.hot)
                .animation(.easeOut(duration: 0.2), value: s.out)
            }
        }
    }
}

/// On whoever hosts this round of a multi-round game: they don't buzz.
struct HostTag: View {
    @Environment(\.colors) private var t

    var body: some View {
        Text("HOST").font(.display(22)).foregroundStyle(Color.ink)
            .padding(.horizontal, 15).padding(.vertical, 4)
            .background(t.gold, in: Capsule())
    }
}

/// The catch-up handicap on a leader's card: "🐢 +200 ms".
private struct CatchUpBadge: View {
    @Environment(\.colors) private var t
    let ms: Int

    var body: some View {
        Text(verbatim: "🐢 +\(ms) ms").font(.display(21)).foregroundStyle(t.gold)
            .lineLimit(1).fixedSize()
            .padding(.horizontal, 15).padding(.vertical, 4)
            .background(Color.ink, in: Capsule())
    }
}

#if DEBUG
#Preview("Board, Christmas colors (03)") {
    ZStack {
        StageBackground()
        if let s = Fixtures.load("board") { TVView(frame: TVFrame.from(s)) }
    }
    .environment(\.colors, ThemeColors(.christmas))
}

#Preview("Board, New Year's colors (03)") {
    ZStack {
        StageBackground()
        if let s = Fixtures.load("board") { TVView(frame: TVFrame.from(s)) }
    }
    .environment(\.colors, ThemeColors(.newyear))
}

#Preview("Board with header and scores (03)") {
    ZStack {
        StageBackground()
        if let s = Fixtures.load("board") { TVView(frame: TVFrame.from(s)) }
    }
}

#endif
