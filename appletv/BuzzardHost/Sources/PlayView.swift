import BuzzardKit
import SwiftUI

/// Running the game: what's on, the buttons for this moment, the board and the players. One
/// column on an iPhone; two on an iPad, with the board next to the buttons.
struct PlayView: View {
    let state: HostState
    let chooseGame: () -> Void
    let showGame: () -> Void

    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t
    @Environment(\.horizontalSizeClass) private var width
    @State private var fix: ResultFix?
    @State private var checking: Check?
    @State private var ask: Ask?

    struct Check: Identifiable { let id = UUID(); let clue: HostScreen.Checkable }

    var body: some View {
        let g = state.game, h = HostScreen(g)
        NavigationStack {
            ScrollViewReader { scroll in
                ScrollView {
                    Group {
                        if width == .regular {
                            HStack(alignment: .top, spacing: 18) {
                                VStack(spacing: 18) { controls(g, h) }.frame(maxWidth: 440)
                                VStack(spacing: 18) { table(g, h) }
                            }
                        } else {
                            VStack(spacing: 18) { controls(g, h); table(g, h) }
                        }
                    }
                    .id("top")
                    .padding(14)
                }
                .scrollDismissesKeyboard(.interactively)
                // A clue was picked, someone buzzed in, …: bring the buttons for it back into view.
                .onChange(of: g.phase) { _, phase in
                    if phase != .board { withAnimation { scroll.scrollTo("top", anchor: .top) } }
                }
            }
            .background(t.night.ignoresSafeArea())
            .foregroundStyle(t.cream)
            .navigationBarTitleDisplayMode(.inline)
            .themedBars(t)
            .toolbar {
                ToolbarItem(placement: .principal) {
                    ThemeImage(kind: .logo).frame(height: 30).accessibilityLabel("Buzzard")
                }
                if h.playing {
                    ToolbarItem(placement: .topBarLeading) {
                        Button("Show the game here", systemImage: "rectangle.inset.filled", action: showGame)
                            .labelStyle(.iconOnly)
                    }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    if h.playing {
                        Button("End game") {
                            ask = Ask(title: "End this game now?",
                                      message: "Scores and progress are lost, and it won't count on the leaderboard.",
                                      button: "End game", destructive: true) { session.act(.end) }
                            if g.match != nil {
                                ask?.title = "End this round now?"
                                ask?.message = "It starts again from the title screen, with the scores it began with."
                                ask?.button = "End round"
                            }
                        }
                        .font(.nunito(15, bold: true)).tint(t.coral)
                    }
                }
                ToolbarItemGroup(placement: .keyboard) {
                    Spacer()
                    Button("Done") { hideKeyboard() }
                }
            }
        }
        .confirms($ask)
        .sheet(item: $fix) { FixView(state: state, fix: $0) }
        .sheet(item: $checking) { CheckView(clue: $0.clue) }
    }

    /// What's happening, and the buttons for it.
    @ViewBuilder private func controls(_ g: GameState, _ h: HostScreen) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            VStack(alignment: .leading, spacing: 4) {
                Text(h.phase).font(.lilita(14)).textCase(.uppercase).kerning(1).foregroundStyle(t.zap)
                    .accessibilityIdentifier("phase")
                Text(h.message).font(.lilita(26)).foregroundStyle(t.gold)
                if let clue = h.clue { Text(clue).font(.nunito(18)) }
                if let answer = h.answer {
                    Text("Answer: \(answer)").font(.nunito(18, bold: true)).foregroundStyle(t.zap)
                }
                if let c = h.check {
                    Button { checking = Check(clue: c) } label: {
                        Label("Check answer: sources", systemImage: "book").font(.nunito(14, bold: true))
                    }
                    .padding(.top, 2)
                }
            }
            .fixedSize(horizontal: false, vertical: true)

            if let m = g.match { MatchPanel(game: g, match: m, games: state.games) { ask = $0 } }
            if h.canStart {
                Button("Start the game") { session.act(.start) }.buttonStyle(.chunky(.go))
            }
            if !h.playing {
                Button("Choose a game", action: chooseGame).buttonStyle(.chunky(.gold))
            }
            if !g.started {
                Button("Show the game here", action: showGame).buttonStyle(.chunky())
                Note("No TV? The game shows on this \(UIDevice.current.model) instead: players tap what they pick, and buzz in on the Buzzard's buttons.")
            }
            if h.showsClueButtons { clueButtons(g, h) }
            if g.phase == .ddWager { DailyDoublePanel(game: g) }
            if g.phase == .finalWager { FinalWagersView(game: g) }
            if g.phase == .finalClue, let f = g.final, f.timer != .off, f.results.isEmpty { FinalTimerView(final: f, deadline: g.deadline) }
            if g.phase == .finalClue || (g.phase == .done && !(g.final?.results.isEmpty ?? true)) {
                FinalResultsView(game: g) { ask = $0 }
            }
            if let l = LadderControls(g), g.started {
                LadderPanel(game: g, controls: l, ask: { ask = $0 }, check: { checking = Check(clue: $0) })
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        if !h.playing, !state.unfinished.isEmpty { UnfinishedPanel(games: state.unfinished) { ask = $0 } }
        if state.audio.available { ReadAloudView(state: state, canReplay: h.canReplay) }
    }

    @ViewBuilder private func clueButtons(_ g: GameState, _ h: HostScreen) -> some View {
        Button("Open buzzing") { session.act(.open) }
            .buttonStyle(.chunky(.go)).disabled(!h.canOpen)
        HStack(spacing: 10) {
            Button("✓ Correct") { session.act(.correct) }.buttonStyle(.chunky(.right)).accessibilityLabel("Correct")
            Button("✗ Wrong") { session.act(.wrong) }.buttonStyle(.chunky(.wrong)).accessibilityLabel("Wrong")
        }
        .disabled(!h.canJudge)
        HStack(spacing: 10) {
            Button(h.revealTitle) { session.act(.reveal) }.buttonStyle(.chunky()).disabled(!h.canReveal)
            Button("Back to board") { session.act(.board) }.buttonStyle(.chunky()).disabled(!h.canGoBack)
        }
        if h.canFix, let c = g.current, c.count == 2 {
            Button("Fix this result…") { fix = ResultFix(g, category: c[0], clue: c[1]) }.buttonStyle(.chunky(small: true))
        }
    }

    /// The board, the players and the all-time table.
    @ViewBuilder private func table(_ g: GameState, _ h: HostScreen) -> some View {
        if g.ladder == nil, g.started {
            BoardGrid(game: g, canPick: h.canPick) { fix = ResultFix(g, category: $0, clue: $1) }
        }
        PlayersPanel(game: g) { ask = $0 }
        LeaderboardPanel(rows: state.hub.leaderboard, ladder: g.ladder != nil)
    }
}

/// Games cut off by a crash, a restart or a power cut: go on with one, or throw its progress away.
struct UnfinishedPanel: View {
    let games: [UnfinishedGame]
    let ask: (Ask) -> Void
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        Panel(title: games.count > 1 ? "Unfinished games" : "Unfinished game") {
            ForEach(games) { g in
                if g.id != games.first?.id { Divider().overlay(t.muted) }
                Text(g.title).font(.lilita(18)).foregroundStyle(t.gold)
                Note("\(g.progress) · stopped \(g.at.formatted(.dateTime.weekday(.abbreviated).hour().minute()))")
                ForEach(g.players) { p in
                    HStack(spacing: 8) {
                        Dot(color: p.color)
                        Text(p.name).lineLimit(1)
                        Spacer()
                        Text(Money.format(p.score)).monospacedDigit()
                    }
                    .font(.nunito(15, bold: true))
                    .accessibilityElement(children: .combine)
                }
                HStack(spacing: 10) {
                    Button("Throw away") {
                        ask(Ask(title: "Throw away this game's progress?", message: "Its scores are lost. The game itself stays in your list.",
                                button: "Throw away", destructive: true) { session.act(.forgetUnfinished(g.id)) })
                    }
                    .buttonStyle(.chunky(small: true)).accessibilityLabel("Throw away \(g.title)")
                    Button("Resume game") { session.act(.resume(g.id)) }
                        .buttonStyle(.chunky(.gold, small: true)).accessibilityLabel("Resume \(g.title)")
                }
            }
        }
    }
}

@MainActor func hideKeyboard() {
    UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
}

/// The board: tap a value to put its clue up, or a played one to fix its result.
struct BoardGrid: View {
    let game: GameState
    let canPick: Bool
    let fix: (Int, Int) -> Void
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        let rows = game.categories.map(\.clues.count).max() ?? 0
        Grid(horizontalSpacing: 6, verticalSpacing: 6) {
            GridRow {
                ForEach(game.categories.indices, id: \.self) { c in
                    Text(game.categories[c].name).font(.lilita(12)).foregroundStyle(t.soft)
                        .multilineTextAlignment(.center).lineLimit(3).minimumScaleFactor(0.6)
                        .frame(maxWidth: .infinity, minHeight: 34, alignment: .bottom)
                }
            }
            ForEach(0..<rows, id: \.self) { q in
                GridRow {
                    ForEach(game.categories.indices, id: \.self) { c in
                        if game.categories[c].clues.indices.contains(q) { cell(c, q) } else { Color.clear.frame(height: 48) }
                    }
                }
            }
        }
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Board")
    }

    private func cell(_ c: Int, _ q: Int) -> some View {
        let x = game.categories[c].clues[q], name = game.categories[c].name
        let shape = RoundedRectangle(cornerRadius: 10)
        return Button {
            if x.used { fix(c, q) } else { session.act(.select(c, q)) }
        } label: {
            VStack(spacing: 0) {
                Text(verbatim: "\(x.value)").font(.lilita(x.used ? 13 : 19))
                if x.used { Text(ResultFix.label(game, x.outcome)).font(.nunito(11, bold: true)) }
            }
            .lineLimit(1).minimumScaleFactor(0.6)
            .foregroundStyle(x.used ? t.muted : t.gold)
            .frame(maxWidth: .infinity, minHeight: 48)
            .background(x.used ? t.usedCell : t.wing, in: shape)
            .overlay(shape.strokeBorder(Color.ink, lineWidth: 2))
            .opacity(x.used || canPick ? 1 : 0.4)
            .contentShape(shape)
        }
        .buttonStyle(.plain)
        .disabled(!x.used && !canPick)
        .accessibilityLabel(x.used ? "\(name), \(x.value), played: \(ResultFix.label(game, x.outcome)). Fix result" : "\(name), \(x.value)")
        .accessibilityIdentifier("cell-\(c)-\(q)")
    }
}

/// Read clues aloud: on or off at any time, and Replay or Stop while something can be read.
struct ReadAloudView: View {
    let state: HostState
    let canReplay: Bool
    @Environment(HostSession.self) private var session

    var body: some View {
        let g = state.game, a = state.audio, on = g.settings.readAloud
        Panel {
            HubToggle(title: "Read clues aloud", value: on) { await session.send(.settings("read_aloud", .bool($0))) }
            if on, canReplay {
                HStack(spacing: 10) {
                    Button("Replay") { session.act(.readReplay) }.buttonStyle(.chunky(small: true))
                    Button("Stop reading") { session.act(.readStop) }.buttonStyle(.chunky(small: true)).disabled(g.read == nil)
                }
            }
            Note(status(a))
        }
    }

    private func status(_ a: AudioState) -> String {
        if a.voice == nil { return "The voice isn't installed yet (it comes with the next update)." }
        if !a.up, (a.game?.ready ?? 0) == 0 { return "Voice service not running: \(a.error ?? "starting…")" }
        return (a.game?.text ?? "No audio yet") + (a.up ? "" : " · voice service not running (ready audio still plays)")
    }
}

struct LeaderboardPanel: View {
    let rows: [LeaderRow]
    let ladder: Bool

    var body: some View {
        Panel(title: "All-time") { LeaderboardTable(rows: rows, ladder: ladder) }
    }
}

struct LeaderboardTable: View {
    let rows: [LeaderRow]
    let ladder: Bool
    @Environment(\.colors) private var t

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if rows.isEmpty {
                Note("Finish a game with named players to start the leaderboard.")
            } else {
                Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 8) {
                    GridRow {
                        Text("Player").frame(maxWidth: .infinity, alignment: .leading)
                        Text(ladder ? "To the top" : "Wins")
                        Text("Best")
                        Text(ladder ? "Climbs" : "Games")
                    }
                    .font(.nunito(12)).foregroundStyle(t.muted)
                    ForEach(rows, id: \.name) { r in
                        GridRow {
                            HStack(spacing: 8) {
                                if let a = r.avatar { Avatar(path: a, color: "#514083", size: 24, border: 0) }
                                Text(r.name).lineLimit(1)
                            }
                            Text("\(r.wins)")
                            Text(Money.format(r.best))
                            Text(r.catchUpGames > 0 ? "\(r.games) (\(r.catchUpGames) 🐢)" : "\(r.games)")
                        }
                        .font(.nunito(15, bold: true)).monospacedDigit()
                    }
                }
                if rows.contains(where: { $0.catchUpGames > 0 }) { Note("🐢 = games played with the catch-up handicap on.") }
            }
        }
    }
}

#if DEBUG
@MainActor private func playPreview(_ name: String) -> some View {
    let state = try! HostState.decode(Fixtures.data(name)!)
    return PlayView(state: state, chooseGame: {}, showGame: {})
        .environment(HostSession(hub: Fixtures.hub, state: state)).font(.nunito(16)).preferredColorScheme(.dark)
}
#Preview("Title") { playPreview("title-joined") }
#Preview("Board") { playPreview("board") }
#Preview("Answering") { playPreview("answering") }
#Preview("Reveal") { playPreview("reveal") }
#Preview("Final wagers") { playPreview("final-wager") }
#Preview("Quiz ladder") { playPreview("ladder-selected") }
#Preview("Multi-round title") { playPreview("match-title") }
#Preview("Round over") { playPreview("match-round-over") }
#endif
