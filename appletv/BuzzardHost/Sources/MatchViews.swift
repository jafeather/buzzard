import BuzzardKit
import SwiftUI

// Multi-round games: several boards in a row, another player hosting each one (BuzzardKit's Match.swift).

/// The round on the Play screen: who hosts it, and on to the next one when it's over.
struct MatchPanel: View {
    let game: GameState
    let match: MatchState
    let games: [GameInfo]
    let ask: (Ask) -> Void
    @Environment(HostSession.self) private var session

    var body: some View {
        let over = game.phase == .done && !match.last
        Panel(title: "\(match.title) · \(match.roundText)") {
            if !game.started {
                RoundHostPicker(game: game, match: match, nobody: "Someone without a buzzer")
                Note("Whoever hosts sees the answers, so they don't play this round. They keep their score.")
                if match.round > 1 {
                    Button("Start over from round 1") {
                        ask(Ask(title: "Start over from round 1?", message: "Every score goes back to 0.",
                                button: "Start over", destructive: true) { session.act(.startOver) })
                    }
                    .buttonStyle(.chunky(small: true))
                }
            } else if over {
                NextRoundButton(match: match)
                if let id = match.nextGame { Note("\(games.first { $0.id == id }?.title ?? id). The scores carry on.") }
            } else {
                Text(match.host.name.isEmpty ? "Someone without a buzzer hosts" : match.host.text)
            }
        }
    }
}

struct NextRoundButton: View {
    let match: MatchState
    @Environment(HostSession.self) private var session

    var body: some View {
        Button("Next: round \(match.round + 1)" + (match.nextHost.map { $0.name.isEmpty ? "" : ", \($0.text)" } ?? "")) { session.act(.nextRound) }
            .buttonStyle(.chunky(.go)).accessibilityIdentifier("next-round")
    }
}

/// Who hosts this round, before it starts. `nobody`: what it's called when all four can play.
struct RoundHostPicker: View {
    let game: GameState
    let match: MatchState
    let nobody: String
    @Environment(HostSession.self) private var session

    var body: some View {
        HubValue(value: match.host.player ?? "", send: { await session.send(.roundHost($0.isEmpty ? nil : $0)) }) { host in
            HStack {
                Text("Host")
                Spacer(minLength: 8)
                Picker("Host of this round", selection: host) {
                    ForEach(game.players) { Text($0.name).tag($0.id) }
                    Text(match.host.player == nil && !match.host.name.isEmpty ? match.host.name : nobody).tag("")
                }
                .pickerStyle(.menu).labelsHidden().accessibilityIdentifier("round-host")
            }
        }
    }
}

/// Between two hosts: nothing with an answer on it shows until the new one has the phone.
struct HandOverView: View {
    let match: MatchState
    let taken: () -> Void
    @Environment(\.colors) private var t

    var body: some View {
        let device = UIDevice.current.model, name = match.host.name
        VStack(spacing: 18) {
            Text(match.roundText).font(.lilita(18)).textCase(.uppercase).kerning(1).foregroundStyle(t.zap)
            Text("Hand this \(device) to \(name.isEmpty ? "the next host" : name)").font(.lilita(34)).foregroundStyle(t.gold)
            Text("The host sees the answers, so everyone who plays this round should close the host's screen on their own phone.")
            Button(name.isEmpty ? "I'm the host" : "I'm \(name)", action: taken)
                .buttonStyle(.chunky(.gold)).frame(maxWidth: 320).padding(.top, 8).accessibilityIdentifier("hand-over")
        }
        .multilineTextAlignment(.center)
        .foregroundStyle(t.cream)
        .padding(24)
        .frame(maxWidth: 560)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(t.night.ignoresSafeArea())
    }
}

/// Puts a new multi-round game together from boards in the library.
struct NewMatchView: View {
    @State var draft: MatchDraft
    let players: [Player]
    let playable: Bool
    let played: () -> Void
    @State private var problem: String?
    @State private var working = false
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("Name, like Family night", text: $draft.title)
                        .textInputAutocapitalization(.sentences).submitLabel(.done)
                        .accessibilityIdentifier("match-title")
                        .onChange(of: draft.title) { _, now in if now.count > 60 { draft.title = String(now.prefix(60)) } }
                    VStack(alignment: .leading, spacing: 8) {
                        Text("How many rounds?")
                        Picker("How many rounds?", selection: Binding(get: { draft.rounds.count }, set: { draft.setCount($0) })) {
                            ForEach(MatchDraft.counts.lowerBound...draft.most, id: \.self) { Text("\($0)").tag($0) }
                        }
                        .pickerStyle(.segmented)
                    }
                } footer: {
                    VStack(alignment: .leading, spacing: 6) {
                        Note("One board for each round. The scores carry on, and each round's host doesn't play in it.")
                        if draft.most < MatchDraft.counts.upperBound {
                            Note("Each round needs its own board, and there are \(draft.boards.count) in the list.")
                        }
                    }
                }
                .listRowBackground(t.plum)
                ForEach(draft.rounds.indices, id: \.self) { i in
                    Section("Round \(i + 1)") {
                        Picker("Board", selection: Binding(get: { draft.rounds.indices.contains(i) ? draft.rounds[i].game : "" },
                                                           set: { draft.setGame($0, round: i) })) {
                            ForEach(draft.boards) { Text($0.title + ($0.playedAt == nil ? "" : " (played)")).tag($0.id) }
                        }
                        Picker("Host", selection: Binding(get: { draft.rounds.indices.contains(i) ? draft.rounds[i].host : "" },
                                                          set: { draft.setHost($0, round: i) })) {
                            Text("Players take turns").tag("")
                            ForEach(players) { Text($0.name).tag($0.name) }
                            Text("Someone without a buzzer").tag("none")
                        }
                    }
                    .listRowBackground(t.plum)
                }
                Section {
                    Picker("Final question", selection: $draft.finals) {
                        Text("In every round").tag(MatchDraft.Finals.each)
                        Text("Only in the last round").tag(MatchDraft.Finals.last)
                        Text("None").tag(MatchDraft.Finals.none)
                    }
                }
                .listRowBackground(t.plum)
                Section {
                    Button("Save") { save(load: false) }.buttonStyle(.textRow)
                    if playable { Button("Save and play") { save(load: true) }.buttonStyle(.textRow) }
                    if let problem { Note(problem, bad: true) }
                }
                .disabled(working)
                .listRowBackground(t.plum)
            }
            .themedForm(t)
            .navigationTitle("Multi-round game").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } } }
        }
    }

    private func save(load: Bool) {
        working = true
        Task {
            problem = await session.run(quiet: true) { [draft] in try await $0.save(draft, load: load) }
            working = false
            guard problem == nil else { return }
            dismiss()
            if load { played() }
        }
    }
}

#if DEBUG
#Preview("Hand over") {
    HandOverView(match: Fixtures.load("match-title-2")!.game.match!) {}.font(.nunito(16)).preferredColorScheme(.dark)
}
#endif
