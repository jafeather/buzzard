import BuzzardKit
import SwiftUI

/// The game on this iPad (or iPhone) instead of a TV, for players on the couch: the TV's screens
/// (../../Shared/Game), where clues, answers and players can be tapped, and a bar below with what
/// comes next. Nobody has to host. Buzzing in stays on the hub's buttons, so it's fair. A quiz ladder
/// needs no buttons, so it also works with no hub at all (`session.local`). There, a board game has
/// buzz pads at the sides of the screen (BuzzPads).
struct CouchView: View {
    let state: HostState
    let chooseGame: () -> Void
    let leave: () -> Void

    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t
    @AppStorage("couchSound") private var sound = true
    /// The moment the answer was asked for (`Couch.moment`): it shows only for as long as that lasts.
    @State private var checked: String?
    @State private var ask: Ask?

    var body: some View {
        let g = state.game, moment = Couch.moment(g)
        let checking = moment != nil && checked == moment
        let frame = checking ? TVFrame.from(state.hub).showingAnswer(g) : TVFrame.from(state.hub)
        GeometryReader { geo in
            if geo.size.width < 600, geo.size.height > geo.size.width {
                TurnSideways(leave: goBack)
            } else {
                BuzzPads(game: g, on: session.local != nil && BuzzPads.useful(g)) {
                    VStack(spacing: 8) {
                        GameCanvas(frame: frame)
                        CouchBar(state: state, step: CouchStep(g, checking: checking), sound: $sound, ask: $ask,
                                 check: { checked = moment }, chooseGame: chooseGame, leave: goBack)
                    }
                }
                .padding(.horizontal, 12).padding(.bottom, 6)
                // The string of lights hangs from the very top, about 48 points down.
                .padding(.top, t.palette.lights ? max(6, 48 - geo.safeAreaInsets.top) : 6)
            }
        }
        .foregroundStyle(t.cream)
        .background {
            ZStack {
                StageBackground()
                if frame.onOverlay { OverlayBackground().transition(.opacity) }
            }
            .animation(.easeInOut(duration: 0.3), value: frame.onOverlay)
        }
        .overlay { FullScreenEffects(frame: frame) }
        .overlay(alignment: .top) { if t.palette.lights { StringLights().ignoresSafeArea() } }
        .environment(\.touch, { tapped($0) })
        .environment(\.noButtons, session.local != nil)
        .confirms($ask)
        .statusBarHidden()
        .persistentSystemOverlays(.hidden)
        .onChange(of: sound, initial: true) { _, on in session.sound.turn(on: on, state: state.hub, base: session.hub.url) }
        .onDisappear { session.sound.turn(on: false, state: nil, base: session.hub.url) }
    }

    /// A game on a hub goes on; one on this device alone ends.
    private func goBack() {
        guard session.local != nil, HostScreen(state.game).playing else { return leave() }
        ask = Ask(title: "Stop this game?", message: state.game.ladder == nil ? "The scores are lost." : "This climb won't count.", button: "Stop the game", destructive: true, action: leave)
    }

    private func tapped(_ tap: ScreenTap) {
        let g = state.game
        guard let action = tap.action(g) else { return }
        switch tap {
        case .lifeline(let letter):                 // can't be undone, and small fingers slip
            let name = LadderControls(g)?.lifelines.first { action == .lifeline($0.id) }?.title ?? letter
            ask = Ask(title: letter == "C" ? "Swap this question?" : letter == "B" ? "Ask the family?" : "Use \(name)?",
                      message: "Each lifeline works once.", button: "Use it") { session.act(action) }
        case .walkAway:
            ask = .walkAway(g) { session.act(action) }
        default:
            session.act(action)
        }
    }
}

private extension HostSession {
    var backTitle: String { local == nil ? "Back to the host screen" : "Back to your games" }
}

extension Ask {
    static func walkAway(_ g: GameState, _ go: @escaping () -> Void) -> Ask {
        Ask(title: "Walk away with \(Money.format(g.ladder?.banked ?? 0))?", message: "That ends the climb.",
            button: "Walk away", action: go)
    }
}

/// The TV's screen, laid out at a TV's size and scaled down to the room there is.
private struct GameCanvas: View {
    let frame: TVFrame

    var body: some View {
        GeometryReader { geo in
            let wide: CGFloat = geo.size.width > geo.size.height ? 1760 : 1300
            // The title screen needs less height, so an iPhone can show it larger.
            let high: CGFloat = switch frame.screen { case .title, .ladderTitle: 720; default: 960 }
            let scale = max(0.05, min(geo.size.width / wide, geo.size.height / high))
            TVView(frame: frame, backdrop: false)
                .padding(.horizontal, 24)               // for what grows: whoever buzzed in, a chosen answer
                .frame(width: geo.size.width / scale, height: geo.size.height / scale)
                .scaleEffect(scale, anchor: .topLeading)
                .frame(width: geo.size.width, height: geo.size.height, alignment: .topLeading)
        }
    }
}

/// The theme's snow or fireworks, made for a 1920×1080 screen, over all of this one.
private struct FullScreenEffects: View {
    let frame: TVFrame

    var body: some View {
        GeometryReader { geo in
            SkyEffects(frame: frame)
                .frame(width: 1920, height: 1080)
                .scaleEffect(max(geo.size.width / 1920, geo.size.height / 1080))
                .frame(width: geo.size.width, height: geo.size.height)
        }
        .ignoresSafeArea()
        .allowsHitTesting(false)
    }
}

/// An upright iPhone is too narrow for a board.
private struct TurnSideways: View {
    let leave: () -> Void
    @Environment(HostSession.self) private var session

    var body: some View {
        VStack(spacing: 18) {
            Image(systemName: "rotate.right").font(.system(size: 54))
            Text("Turn your phone sideways to play on it").font(.lilita(24)).multilineTextAlignment(.center)
            Button(session.backTitle, action: leave).buttonStyle(.chunky()).frame(maxWidth: 300)
        }
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// What comes next, with leaving on the left and the sound on the right.
private struct CouchBar: View {
    let state: HostState
    let step: CouchStep
    @Binding var sound: Bool
    @Binding var ask: Ask?
    let check: () -> Void
    let chooseGame: () -> Void
    let leave: () -> Void
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        let g = state.game
        HStack(spacing: 12) {
            icon("xmark", session.backTitle, action: leave)
            now(g).frame(maxWidth: .infinity)
            if HostScreen(g).canReplay, g.settings.readAloud {
                icon("arrow.counterclockwise", "Read it again") { session.act(.readReplay) }
            }
            icon(!sound ? "speaker.slash.fill" : "speaker.wave.2.fill", sound ? "Turn the sound off here" : "Turn the sound on here") { sound.toggle() }
                .symbolEffect(.variableColor.iterative, options: .repeating, isActive: session.sound.reading.speaking)
        }
        .dynamicTypeSize(...DynamicTypeSize.xLarge)
        .padding(10)
        .background(t.night.opacity(0.85), in: RoundedRectangle(cornerRadius: 18))
        .overlay(RoundedRectangle(cornerRadius: 18).strokeBorder(Color.ink, lineWidth: 2))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("couch-bar")
    }

    private func icon(_ name: String, _ label: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: name).font(.system(size: 18, weight: .bold)).foregroundStyle(t.soft)
                .frame(width: 44, height: 44).background(t.plum, in: Circle()).contentShape(Circle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(label)
    }

    @ViewBuilder private func now(_ g: GameState) -> some View {
        switch step {
        case .title:
            HStack(spacing: 12) {
                Button("Start the game") { session.act(.start) }.buttonStyle(.chunky(.go))
                if let m = g.match { RoundHostPicker(game: g, match: m, nobody: "Nobody, all play").fixedSize() }
                Button("Choose a game", action: chooseGame).buttonStyle(.chunky())
                if state.audio.available {
                    HubToggle(title: "Read aloud", value: g.settings.readAloud) { await session.send(.settings("read_aloud", .bool($0))) }
                        .font(.nunito(16, bold: true)).fixedSize()
                }
            }
        case let .pick(p):
            line(p.map { "\($0.name), tap a clue" } ?? "Tap a clue to start")
        case let .reading(byItself):
            if byItself {
                line(session.local != nil ? "Listen! The pads light up when it's time to buzz" : "Buttons ready! Buzzing opens by itself")
            } else {
                row("Read the clue, then:") { Button("Open buzzing") { session.act(.open) }.buttonStyle(.chunky(.go, fill: false)) }
            }
        case .buzz:
            row(session.local != nil ? "Touch your pad!" : "Press your button on the Buzzard!") {
                Button("Nobody knows it") { session.act(.reveal) }.buttonStyle(.chunky(fill: false))
            }
        case let .answering(p):
            row("\(p?.name ?? "Player"), say your answer out loud. Then:") {
                Button("Check the answer", action: check).buttonStyle(.chunky(.gold, fill: false))
            }
        case let .check(p):
            row("Did \(p?.name ?? "the player") get it?") {
                Button("✓ Got it") { session.act(.correct) }.buttonStyle(.chunky(.right, fill: false)).accessibilityLabel("Got it")
                Button("✗ Missed it") {
                    Task { for a in Couch.missed { guard await session.send(a) else { return } } }
                }
                .buttonStyle(.chunky(.wrong, fill: false)).accessibilityLabel("Missed it")
            }
        case .timeUp:
            HStack(spacing: 12) {
                Button("Show the answer") { session.act(.reveal) }.buttonStyle(.chunky(.gold))
                Button("Back to the board") { session.act(.board) }.buttonStyle(.chunky())
            }
        case .answered:
            Button("Back to the board") { session.act(.board) }.buttonStyle(.chunky(.go)).frame(maxWidth: 420)
        case let .dailyDouble(player, players):
            DailyDoubleWager(player: player, players: players)
        case let .finalWagers(players, waiting):
            FinalWagers(players: players, waiting: waiting)
        case .finalClue:
            row(g.final?.timer == .up ? "Time's up! Pens down." : "Write down your answers. Everybody done?") {
                if g.final?.timer == .ready {
                    Button("Start the timer") { session.act(.finalTimer) }.buttonStyle(.chunky(.go, fill: false))
                }
                Button("Show the answer", action: check).buttonStyle(.chunky(.gold, fill: false))
            }
        case let .finalCheck(answer, waiting):
            VStack(spacing: 8) {
                line(answer)
                HStack(spacing: 14) { ForEach(waiting) { finalist($0) } }
            }
        case .choose:
            row(session.local != nil ? "Tap your answer" : "Tap your answer, or press its color") { walkAway(g) }
        case .menu:
            line("Tap one, or press the host button to go back")
        case let .confirm(letter):
            HStack(spacing: 12) {
                Button("Lock in \(letter)") { session.act(.lock) }.buttonStyle(.chunky(.go))
                walkAway(g)
            }
        case let .next(title):
            Button(title) { session.act(.next) }.buttonStyle(.chunky(.go)).frame(maxWidth: 420)
        case .wait:
            line(g.message ?? "")
        case let .roundOver(m):
            NextRoundButton(match: m).frame(maxWidth: 520)
        case .done:
            HStack(spacing: 12) {
                Button("Play it again") { session.act(.load(g.match?.id ?? g.id)) }.buttonStyle(.chunky())
                Button("Choose another game", action: chooseGame).buttonStyle(.chunky(.gold))
            }
        }
    }

    private func line(_ text: String) -> some View {
        Text(text).font(.lilita(20)).foregroundStyle(t.gold).lineLimit(2).minimumScaleFactor(0.7)
            .multilineTextAlignment(.center).frame(minHeight: 50)
    }

    private func row<Buttons: View>(_ text: String, @ViewBuilder _ buttons: () -> Buttons) -> some View {
        HStack(spacing: 14) { line(text); buttons().fixedSize() }
    }

    private func walkAway(_ g: GameState) -> some View {
        Button("Walk away: \(Money.format(g.ladder?.banked ?? 0))") { ask = .walkAway(g) { session.act(.walkAway) } }
            .buttonStyle(.chunky(fill: false)).fixedSize()
    }

    private func finalist(_ p: Player) -> some View {
        HStack(spacing: 8) {
            Dot(color: p.color)
            Text(p.name).font(.nunito(16, bold: true)).lineLimit(1)
            Button("✓") { session.act(.finalJudge(p.id, true)) }
                .buttonStyle(.chunky(.right, small: true, fill: false)).accessibilityLabel("\(p.name) is right")
            Button("✗") { session.act(.finalJudge(p.id, false)) }
                .buttonStyle(.chunky(.wrong, small: true, fill: false)).accessibilityLabel("\(p.name) is wrong")
        }
    }
}

/// An amount to risk, by tapping: no keyboard.
private struct WagerPad: View {
    let title: String
    let wager: Wager
    let lock: (Int) -> Void
    @State private var amount: Int
    @Environment(\.colors) private var t

    init(title: String, wager: Wager, lock: @escaping (Int) -> Void) {
        self.title = title
        self.wager = wager
        self.lock = lock
        _amount = State(initialValue: wager.start)
    }

    var body: some View {
        VStack(spacing: 8) {
            Text(title).font(.lilita(18)).foregroundStyle(t.gold).lineLimit(1).minimumScaleFactor(0.7)
            HStack(spacing: 10) {
                Button("−") { amount = wager.step(amount, up: false) }.buttonStyle(.chunky(fill: false))
                    .disabled(amount == wager.range.lowerBound).accessibilityLabel("Less")
                Text(Money.format(amount)).font(.lilita(26)).monospacedDigit().lineLimit(1).minimumScaleFactor(0.6)
                    .frame(minWidth: 90).accessibilityIdentifier("wager")
                Button("+") { amount = wager.step(amount, up: true) }.buttonStyle(.chunky(fill: false))
                    .disabled(amount == wager.range.upperBound).accessibilityLabel("More")
                Button("Half") { amount = wager.half }.buttonStyle(.chunky(small: true, fill: false))
                Button("All in") { amount = wager.range.upperBound }.buttonStyle(.chunky(small: true, fill: false))
                Button("Lock it in") { lock(amount) }.buttonStyle(.chunky(.go, fill: false))
            }
        }
    }
}

private struct DailyDoubleWager: View {
    let player: Player?
    let players: [Player]
    @State private var chosen: String?
    @Environment(HostSession.self) private var session

    var body: some View {
        if let p = player ?? players.first(where: { $0.id == chosen }) ?? (players.count == 1 ? players.first : nil) {
            WagerPad(title: "\(p.name), how much will you risk?", wager: .dailyDouble(p)) { session.act(.dailyDouble(p.id, $0)) }
                .id(p.id)
        } else {
            HStack(spacing: 10) {
                Text("Who picked it?").font(.lilita(18))
                ForEach(players) { p in PlayerButton(player: p) { chosen = p.id } }
            }
        }
    }
}

/// Everyone's final wager in turn, kept from the others.
private struct FinalWagers: View {
    let players: [Player]
    let waiting: [Player]
    @State private var entering: String?
    @Environment(HostSession.self) private var session

    var body: some View {
        if let p = players.first(where: { $0.id == entering }) {
            WagerPad(title: "\(p.name), only you look! How much will you risk?", wager: .final(p)) { amount in
                Task { if await session.send(.finalWager(p.id, amount)) { entering = nil } }
            }
            .id(p.id)
        } else {
            HStack(spacing: 10) {
                ForEach(players) { p in
                    PlayerButton(player: p, done: !waiting.contains(p)) { entering = p.id }.disabled(p.score <= 0)
                }
                Button("Show the final clue") { session.act(.finalClue) }.buttonStyle(.chunky(.go, fill: false))
                    .disabled(!waiting.isEmpty)
            }
        }
    }
}

private struct PlayerButton: View {
    let player: Player
    var done = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 7) {
                Dot(color: player.color)
                Text(player.name).lineLimit(1)
                if done { Image(systemName: "checkmark.circle.fill") }
            }
        }
        .buttonStyle(.chunky(fill: false))
        .accessibilityLabel(done ? "\(player.name), ready" : player.name)
    }
}

#if DEBUG
@MainActor private func couchPreview(_ name: String) -> some View {
    let state = try! HostState.decode(Fixtures.data(name)!)
    return CouchView(state: state, chooseGame: {}, leave: {})
        .environment(HostSession(hub: Fixtures.hub, state: state)).font(.nunito(16)).preferredColorScheme(.dark)
}
#Preview("Title") { couchPreview("title-joined") }
#Preview("Board") { couchPreview("board") }
#Preview("Answering") { couchPreview("answering") }
#Preview("Daily Double") { couchPreview("daily-double") }
#Preview("Final wagers") { couchPreview("final-wager") }
#Preview("Quiz ladder") { couchPreview("ladder-selected") }
#Preview("Round over") { couchPreview("match-round-over") }
#endif
