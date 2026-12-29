import BuzzardKit
import SwiftUI

/// The game library: play, look through, star, archive and import games.
struct GamesView: View {
    let state: HostState
    let played: () -> Void

    @State private var archived: [GameInfo]?
    @State private var preview: GameInfo?
    @State private var playNext: GameInfo?          // asked for in the preview: once that's closed
    @State private var importing = false
    @State private var making = false
    @State private var match: MatchDraft?          // a new multi-round game being put together
    @State private var joining = false
    @State private var ask: Ask?
    @State private var keeping: [String: Double] = [:]      // copies being made: how far along
    @State private var changed: Set<String> = []            // kept here, but different on the hub now
    @Environment(HostSession.self) private var session
    @Environment(\.localStore) private var store
    @Environment(\.colors) private var t

    var body: some View {
        let playing = HostScreen(state.game).playing
        NavigationStack {
            List {
                if playing {
                    Section { Note("A game is on. End it on the Play tab to start another one.") }.listRowBackground(t.plum)
                }
                Section {
                    if let m = state.maker { maker(m) }
                    else { Note("This hub can't make new games yet. It updates by itself when no game is on.") }
                    Button("New multi-round game") {
                        match = MatchDraft(games: state.games, players: state.game.players)
                        if match != nil { joining = true }
                        else { session.alert = "A multi-round game needs at least two boards in the list, one for each round." }
                    }
                    .buttonStyle(.chunky()).padding(.vertical, 4)
                    Note("Everyone hosts a round, and the scores carry on.")
                }
                .listRowBackground(t.plum)
                Section {
                    ForEach(state.games) { row($0, playing: playing) }
                    if state.games.isEmpty { Note("No games.") }
                }
                .listRowBackground(t.plum)
                Section {
                    if let archived {
                        ForEach(archived) { row($0, playing: playing) }
                        if archived.isEmpty { Note("No archived games.") }
                        Button("Hide archived games") { self.archived = nil }.buttonStyle(.textRow)
                    } else {
                        Button("Show archived games") { Task { await loadArchived() } }.buttonStyle(.textRow)
                    }
                }
                .listRowBackground(t.plum)
            }
            .themedForm(t)
            .themedBars(t)
            .navigationTitle("Games").navigationBarTitleDisplayMode(.inline)       // the large one stayed away until scrolled
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    Button("Import", systemImage: "square.and.arrow.down") { importing = true }
                }
            }
        }
        .confirms($ask)
        .sheet(item: $preview, onDismiss: {
            if let g = playNext { playNext = nil; play(g) }
        }) { g in
            GamePreview(info: g, audio: state.audio, playable: !playing) { playNext = g }
        }
        .sheet(isPresented: $making) { MakeView(state: state, played: played) }
        .sheet(isPresented: $joining) {
            if let match { NewMatchView(draft: match, players: state.game.players, playable: !playing, played: played) }
        }
        .sheet(isPresented: $importing) { ImportView(playable: !playing, played: played) }
        // Something changed on the hub (here or on another device): the archive may have, too.
        .onChange(of: state.games) { if archived != nil { Task { await loadArchived() } } }
        .task(id: state.games) { await compare() }
        .onChange(of: playing) { if archived != nil { Task { await loadArchived() } } }
    }

    @ViewBuilder private func maker(_ m: MakerState) -> some View {
        Button { making = true } label: { Label("Make a new game", systemImage: "sparkles") }
            .buttonStyle(.chunky(.gold)).padding(.vertical, 4)
        if m.working {
            HStack(spacing: 10) { ProgressView(); Text(m.step) }
        } else if m.phase == .done, let title = m.title {
            Note("\"\(title)\" is ready. Look it over before you play.")
        } else if m.phase == .choose {
            Note("The categories for your new game are ready to look at.")
        }
    }

    private func row(_ g: GameInfo, playing: Bool) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Button { preview = g } label: {
                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 6) {
                        if g.starred { Image(systemName: "star.fill").foregroundStyle(t.gold).accessibilityLabel("Starred") }
                        Text(g.title).font(.lilita(18)).foregroundStyle(t.cream)
                    }
                    Note(g.summary)
                    HStack(spacing: 6) {
                        if g.id == state.game.match?.id ?? state.game.id { Tag(text: "on the TV") }
                        if let d = g.playedAt { Tag(text: "played \(d.formatted(.dateTime.month(.abbreviated).day()))") }
                        if g.hasSources { Tag(text: "sources") }
                        if state.audio.voice != nil, let a = state.audio.games[g.id]?.tag { Tag(text: a) }
                    }
                    .lineLimit(1)
                    if let d = g.archivesAt, d > .now {
                        Note("Goes to the archive \(d.formatted(.dateTime.weekday(.abbreviated).hour().minute())). Star it to keep it here.")
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityHint("Shows the questions and answers")
            HStack(spacing: 8) {
                Button("Play") { play(g) }.buttonStyle(.chunky(.gold, small: true)).disabled(playing)
                    .accessibilityLabel("Play \(g.title)")
                if g.archived {
                    Button("Restore") { archive(g, false) }.buttonStyle(.chunky(small: true))
                } else {
                    Button { Task { await session.run { try await $0.star(g.id, !g.starred) } } } label: {
                        Image(systemName: g.starred ? "star.slash" : "star")
                    }
                    .buttonStyle(.chunky(small: true, fill: false)).accessibilityLabel(g.starred ? "Remove star" : "Star")
                    Button { archive(g, true) } label: { Image(systemName: "archivebox") }
                        .buttonStyle(.chunky(small: true, fill: false)).accessibilityLabel("Archive")
                }
            }
            if store?.playable(g) == true { keeper(g) }
        }
        .padding(.vertical, 4)
    }

    /// Copies the game to this device, to play it with no hub.
    @ViewBuilder private func keeper(_ g: GameInfo) -> some View {
        let device = UIDevice.current.model
        if let done = keeping[g.id] {
            ProgressView(value: done) { Note("Copying to this \(device)…") }
        } else if let copy = store?.kept(g.id) {
            let more = (state.audio.games[g.id]?.ready ?? 0) > copy.recordings
            if changed.contains(g.id) || more {
                Button("Update the copy on this \(device)") { keep(g) }.buttonStyle(.chunky(small: true, fill: false))
                    .accessibilityLabel("Update the copy of \(g.title) on this \(device)")
            } else {
                Label("On this \(device), also without the hub", systemImage: "checkmark.circle.fill")
                    .font(.nunito(13, bold: true)).foregroundStyle(t.zap)
            }
        } else {
            Button("Keep on this \(device)") { keep(g) }.buttonStyle(.chunky(small: true, fill: false))
                .accessibilityLabel("Keep \(g.title) on this \(device)")
        }
    }

    private func keep(_ g: GameInfo) {
        guard let store, keeping[g.id] == nil else { return }
        keeping[g.id] = 0
        let players = state.game.players
        Task {
            await session.run { api in
                let copy = try await api.copy(g.id, players: players) { done in Task { @MainActor in if keeping[g.id] != nil { keeping[g.id] = done } } }
                try await store.keep(copy)
            }
            keeping[g.id] = nil
            changed.remove(g.id)
        }
    }

    /// Finds the copies that aren't what the hub has any more.
    private func compare() async {
        guard let store else { return }
        for g in state.games where store.kept(g.id) != nil {
            guard let now = try? await session.api.gameFile(g.id) else { continue }
            if store.matches(now, g.id) { changed.remove(g.id) } else { changed.insert(g.id) }
        }
    }

    private func play(_ g: GameInfo) {
        ask = Ask(title: g.nextRound.map { "Go on with round \($0)?" } ?? "Put \"\(g.title)\" on the TV?",
                  message: g.nextRound == nil ? "Scores reset." : "The scores so far are kept.", button: "Play") {
            Task { if await session.send(.load(g.id)) { played() } }
        }
    }

    private func archive(_ g: GameInfo, _ on: Bool) {
        let go: () -> Void = { Task { await session.run { try await $0.archive(g.id, on) } } }
        guard on else { return go() }
        ask = Ask(title: "Archive \"\(g.title)\"?", message: "It's hidden from the list, not deleted. Restore it any time.",
                  button: "Archive", action: go)
    }

    private func loadArchived() async {
        do {
            archived = try await session.api.games(archived: true).filter(\.archived)
                .sorted { ($0.playedAt ?? .distantPast) > ($1.playedAt ?? .distantPast) }       // last played first
        }
        catch { session.alert = error.localizedDescription }
    }
}

/// Every question and answer of a saved game, with its sources.
private struct GamePreview: View {
    let info: GameInfo
    let audio: AudioState
    let playable: Bool
    let play: () -> Void
    @State private var game: SavedGame?
    @State private var warnings: [String] = []
    @State private var problem: String?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Text(info.title).font(.lilita(22)).foregroundStyle(t.gold)
                    Note(info.summary)
                    if info.rounds == nil { Note("Answers are shown: keep this screen from the players.") }
                    else { Note("The scores carry on from round to round. Where no host is named, the players take turns.") }
                    if audio.voice != nil, let a = audio.games[info.id] { Note(a.text) }
                    if let problem { Note(problem, bad: true) }
                    if game == nil, problem == nil { ProgressView() }
                }
                .listRowBackground(t.plum)
                if !warnings.isEmpty {
                    Section {
                        ForEach(warnings, id: \.self) { Text($0).font(.nunito(14)) }
                    } header: { Text("Problems in this game") } footer: {
                        Note("Ask your AI to \"fix the problems in this game\" (it can read this list too).")
                    }
                    .listRowBackground(t.plum)
                }
                if let rounds = info.rounds {
                    Section("Rounds") {
                        ForEach(rounds.indices, id: \.self) { i in
                            VStack(alignment: .leading, spacing: 3) {
                                Text("\(i + 1). \(rounds[i].title ?? "Its board is gone")").font(.nunito(16, bold: true))
                                if !["", "none"].contains(rounds[i].host.lowercased()) { Note("\(rounds[i].host) hosts") }
                            }
                        }
                    }
                    .listRowBackground(t.plum)
                }
                ForEach(game?.sections ?? []) { s in
                    Section(s.title) {
                        ForEach(s.entries.indices, id: \.self) { EntryView(q: s.entries[$0]) }
                    }
                    .listRowBackground(t.plum)
                }
            }
            .themedForm(t)
            .navigationTitle("Preview").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } }
                if playable {
                    ToolbarItem(placement: .confirmationAction) { Button("Play") { play(); dismiss() } }
                }
            }
        }
        .task {
            do { game = try await session.api.game(info.id) } catch { problem = error.localizedDescription }
            warnings = (try? await session.api.check(info.id)) ?? []
        }
    }

}

/// A question with its answer, sources and notes.
struct EntryView: View {
    let q: SavedGame.Entry
    @Environment(\.colors) private var t

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                if let v = q.value { Text(Money.format(v)).font(.nunito(15, bold: true)).foregroundStyle(t.gold) }
                Text(q.text)
            }
            Text(q.answer).font(.nunito(16, bold: true)).foregroundStyle(t.zap)
            if q.dailyDouble { Tag(text: "Daily Double") }
            if !q.wrong.isEmpty { Note("Wrong: " + q.wrong.joined(separator: " · ")) }
            if let say = q.say { Note("Read aloud as: \(say)") }
            if let r = q.refs, !r.isEmpty { ReferencesView(refs: r) }
        }
        .buttonStyle(.text())                   // so each link in the row is its own button
    }
}

/// Paste a game written by any AI assistant.
private struct ImportView: View {
    let playable: Bool
    let played: () -> Void
    @State private var text = ""
    @State private var problem: String?
    @State private var saved: String?
    @State private var giveaways: (list: [String], load: Bool)?
    @State private var working = false
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextEditor(text: $text).font(.system(size: 13, design: .monospaced)).frame(minHeight: 180)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                        .accessibilityLabel("Game JSON")
                    PasteButton(payloadType: String.self) { items in
                        Task { @MainActor in text = items.first ?? "" }
                    }
                } footer: {
                    Note("Paste a game (JSON) from any AI assistant. AIs connected to the hub can save games directly.")
                }
                .listRowBackground(t.plum)
                if let giveaways {
                    Section {
                        ForEach(giveaways.list, id: \.self) { Text($0).font(.nunito(14)) }
                        Button("Save anyway") { save(load: giveaways.load, anyway: true) }.buttonStyle(.textRow)
                    } header: { Text("These clues give their answer away") } footer: {
                        Note("Ask your AI to rewrite them, or save the game as it is.")
                    }
                    .listRowBackground(t.plum)
                }
                Section {
                    Button("Save") { save(load: false) }.buttonStyle(.textRow)
                    if playable { Button("Save and play") { save(load: true) }.buttonStyle(.textRow) }
                    if let problem { Note(problem, bad: true) }
                    if let saved { Text(saved).foregroundStyle(t.zap) }
                }
                .disabled(working || text.isEmpty)
                .listRowBackground(t.plum)
            }
            .themedForm(t)
            .navigationTitle("Import a game").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } } }
        }
    }

    private func save(load: Bool, anyway: Bool = false) {
        working = true
        problem = nil; saved = nil; giveaways = nil
        Task {
            do {
                let r = try await session.api.importGame(text, load: load, allowGiveaways: anyway)
                let w = r.warnings ?? []
                text = ""
                if load, w.isEmpty { dismiss(); played() }
                else { saved = "Saved." + (w.isEmpty ? "" : " Heads up: " + w.prefix(4).joined(separator: "; ") + (w.count > 4 ? "…" : "")) }
            } catch HubError.giveaways(let list) {
                giveaways = (list, load)
            } catch {
                problem = error.localizedDescription
            }
            working = false
        }
    }
}
