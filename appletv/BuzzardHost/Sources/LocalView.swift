import BuzzardKit
import SwiftUI

/// Playing on this device alone: the games on it, then the game itself (the same screens as with a hub).
struct LocalView: View {
    let session: HostSession
    let store: LocalStore
    @Environment(\.colors) private var t

    var body: some View {
        Group {
            if let state = session.state {
                CouchView(state: state, chooseGame: { session.close() }, leave: { session.close() })
            } else {
                LocalHome(store: store)
            }
        }
        .background(t.night.ignoresSafeArea())
        .showsProblems(of: session)
        .task { session.start() }
        .onChange(of: session.state != nil, initial: true) { _, on in UIApplication.shared.isIdleTimerDisabled = on }
        .onDisappear { UIApplication.shared.isIdleTimerDisabled = false }
    }
}

/// The games on this device, the players, and the few settings that matter without a hub.
private struct LocalHome: View {
    @Bindable var store: LocalStore
    @State private var ask: Ask?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t
    @Environment(\.changeMode) private var changeMode

    var body: some View {
        let device = UIDevice.current.model
        Form {
            Section {
                VStack(spacing: 8) {
                    ThemeImage(kind: .logo).frame(maxWidth: 260)
                    Text("Play on this \(device)").font(.lilita(24)).foregroundStyle(t.gold)
                }
                .frame(maxWidth: .infinity)
                .listRowBackground(Color.clear)
            }
            Section {
                ForEach(store.games) { row($0) }
            } header: { Text("Games") } footer: {
                Note("For more games: open Buzzer game near your Buzzard, go to Games, and tap Keep on this \(device). They come with their recorded voice.")
            }
            .listRowBackground(t.plum)
            Section {
                ForEach(LocalPlayer.ids, id: \.self) { PlayerRow(store: store, player: $0) }
            } header: { Text("Players") } footer: { Note("Only players with a name get on the all-time tables."
                     + (store.games.contains { $0.type == "jeopardy" } ? " The delay is a head start for the others in board games: the player's touches count that much later." : "")) }
            .listRowBackground(t.plum)
            Section("Settings") {
                Toggle("Read questions aloud", isOn: $store.readAloud)
                Picker("Quiz Ladder: time to answer", selection: $store.questionTimerS) {
                    ForEach([0, 15, 30, 45, 60, 90, 120], id: \.self) { Text($0 == 0 ? "No limit" : "\($0) seconds").tag($0) }
                }
                if store.games.contains(where: { $0.type == "jeopardy" }) {
                    Picker("Final round: time to answer", selection: $store.finalTimerS) {
                        ForEach([0, 15, 30, 45, 60, 90, 120], id: \.self) { Text($0 == 0 ? "No timer" : "\($0) seconds").tag($0) }
                    }
                }
                Picker("Theme", selection: $store.themeChoice) {
                    Text("By date").tag("auto")
                    ForEach(store.themes.choices, id: \.id) { Text($0.label).tag($0.id) }
                }
                .onChange(of: store.themeChoice) { session.start() }
            }
            .listRowBackground(t.plum)
            table("Quiz Ladder", "ladder")
            if store.games.contains(where: { $0.type == "jeopardy" }) { table("Board games", "jeopardy") }
            Section {
                Button(PlayMode.buzzers.title) { changeMode(.buzzers) }.buttonStyle(.textRow)
                Button("Back to the start") { changeMode(nil) }.buttonStyle(.textRow)
            } footer: { Note(PlayMode.buzzers.about) }
            .listRowBackground(t.plum)
        }
        .themedForm(t)
        .confirms($ask)
    }

    private func table(_ title: String, _ type: String) -> some View {
        Section("All-time: \(title)") { LeaderboardTable(rows: store.leaderboard(type), ladder: type == "ladder") }
            .listRowBackground(t.plum)
    }

    private func row(_ g: LocalStore.Game) -> some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 3) {
                Text(g.title).font(.lilita(18))
                Note([g.type == "ladder" ? "Quiz Ladder" : "Board game", g.about, g.audience].filter { !$0.isEmpty }.joined(separator: " · "))
                if g.kept { Tag(text: g.recordings > 0 ? "from your Buzzard, with its voice" : "from your Buzzard") }
            }
            Spacer(minLength: 0)
            Button("Play") { hideKeyboard(); session.act(.load(g.id)) }.buttonStyle(.chunky(.gold, small: true, fill: false))
                .accessibilityLabel("Play \(g.title)")
        }
        .padding(.vertical, 4)
        .swipeActions {
            if g.kept {
                Button("Remove") {
                    ask = Ask(title: "Remove \"\(g.title)\" from this \(UIDevice.current.model)?", message: "The game on your Buzzard stays.",
                              button: "Remove", destructive: true) { store.remove(g.id) }
                }
                .tint(.red)
            }
        }
    }
}

/// A player's picture and name; the name is saved on Return, or when tapping elsewhere.
private struct PlayerRow: View {
    let store: LocalStore
    let player: String
    @State private var text = ""
    @FocusState private var focused: Bool

    var body: some View {
        HStack(spacing: 12) {
            Avatar(path: store.avatar(store.name(player))?.absoluteString, color: LocalPlayer.colors[player] ?? "", size: 40, border: 3)
            TextField("Name", text: $text)
                .textInputAutocapitalization(.words).autocorrectionDisabled().submitLabel(.done)
                .focused($focused)
                .onAppear { text = store.name(player) }
                .onDisappear(perform: save)
                .onChange(of: focused) { _, now in if !now { save() } }
                .accessibilityLabel("Name of the \((LocalPlayer.colorNames[player] ?? "").lowercased()) player")
                .accessibilityIdentifier("name-\(player)")
            if store.games.contains(where: { $0.type == "jeopardy" }) {
                Picker("Buzzes", selection: Binding(get: { store.handicap(store.name(player)) }, set: { store.setHandicap(store.name(player), $0) })) {
                    ForEach(delays, id: \.self) { Text($0 == 0 ? "no delay" : "+\($0) ms").tag($0) }
                }
                .labelsHidden()
                .accessibilityLabel("How much later \(store.name(player))'s touches count")
            }
        }
    }

    /// Steps of 0.1 second, and whatever came from the Buzzard.
    private var delays: [Int] { Set([0, 100, 200, 300, 400, 500, store.handicap(store.name(player))]).sorted() }

    private func save() {
        if text != store.name(player) { store.setName(player, text) }
        text = store.name(player)
    }
}
