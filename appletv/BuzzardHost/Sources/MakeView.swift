import BuzzardKit
import SwiftUI

/// Making a new game with the owner's AI account, like the web's /make: the form, the
/// categories, the wait, and the game to look over. The hub does the work, so this can be closed.
struct MakeView: View {
    let state: HostState
    let played: () -> Void
    @State private var brief = GameBrief()
    @State private var problem: String?
    @State private var finished: MakerState?        // the game looked over here, while a question is replaced
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Group {
                if let m = state.maker, m.connected {
                    switch m.phase {
                    case .lineup, .writing, .replacing: Working(maker: m) { call { try await $0.cancelMaking() } }
                    case .choose: ChooseCategories(maker: m, problem: problem, call: call)
                    case .done: DoneGame(state: state, maker: m, problem: problem, call: call) { dismiss(); played() }
                    case .idle, .error:
                        let why = problem ?? (m.phase == .error ? m.error : nil)
                        if m.phase == .error, let finished {        // no better question was found: the game is still fine
                            DoneGame(state: state, maker: finished, problem: why, call: call) { dismiss(); played() }
                        } else {
                            BriefForm(brief: $brief, maker: m, problem: why, call: call)
                        }
                    }
                } else {
                    AIAccountView(state: state)
                }
            }
            .themedForm(t)
            .themedBars(t)
            .navigationTitle("Make a new game").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } }
                ToolbarItemGroup(placement: .keyboard) {
                    Spacer()
                    Button("Done") { hideKeyboard() }
                }
            }
        }
        .tint(t.gold)
        .onChange(of: state.maker?.phase, initial: true) { _, phase in
            problem = nil
            switch phase {
            case .done: finished = state.maker
            case .replacing, .error, nil: break
            default: finished = nil
            }
        }
    }

    private func call(_ c: @escaping @Sendable (HubAPI) async throws -> Void) {
        problem = nil
        hideKeyboard()
        Task { problem = await session.run(quiet: true, c) }
    }
}

private typealias Call = (@escaping @Sendable (HubAPI) async throws -> Void) -> Void

// MARK: the form

private struct BriefForm: View {
    @Binding var brief: GameBrief
    let maker: MakerState
    let problem: String?
    let call: Call
    @State private var newName = ""
    @State private var nudge: String?
    @State private var missing: String?
    @FocusState private var inTopics: Bool
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        Form {
            if let p = missing ?? problem { Section { Note(p, bad: true) }.listRowBackground(t.plum) }
            Section("Kind of game") {
                Picker("Kind of game", selection: $brief.kind) {
                    Text("Full board").tag(GameBrief.Kind.full)
                    Text("Quick board").tag(GameBrief.Kind.quick)
                    Text("Quiz Ladder").tag(GameBrief.Kind.ladder)
                }
                .pickerStyle(.segmented).labelsHidden()
            }
            .listRowBackground(t.plum)
            Section {
                ForEach($brief.players) { $p in
                    HStack {
                        Toggle(isOn: $p.plays) { Text(p.name) }.toggleStyle(CheckStyle())
                        Spacer()
                        Picker("\(p.name)'s age", selection: Binding(get: { p.age }, set: { age in
                            p.age = age
                            guard let age else { return }
                            p.plays = true
                            let name = p.name
                            Task { await session.run(quiet: true) { try await $0.act(.age(name, age)) } }
                        })) {
                            Text("Age?").tag(PlayerAge?.none)
                            ForEach(PlayerAge.choices, id: \.self) { Text($0.text).tag(PlayerAge?.some($0)) }
                        }
                        .labelsHidden()
                    }
                }
                HStack {
                    TextField("Someone else", text: $newName).textInputAutocapitalization(.words).autocorrectionDisabled()
                        .onSubmit(add)
                    Button("Add", action: add).buttonStyle(.text()).disabled(newName.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            } header: { Text("Who's playing") } footer: { Note("Only the ages go to \(ai), never the names.") }
            .listRowBackground(t.plum)
            Section("Topics") {
                TextField("Harry Potter, volcanoes, 90s music… or leave it empty for a surprise", text: $brief.topics, axis: .vertical)
                    .lineLimit(2...5).focused($inTopics).accessibilityLabel("Topics")
                if let nudge { Text(nudge).font(.nunito(14)).foregroundStyle(t.gold) }
            }
            .listRowBackground(t.plum)
            Section("How hard") {
                Picker("How hard", selection: $brief.difficulty) {
                    ForEach(["easy", "medium", "hard", "mixed"], id: \.self) { Text($0.capitalized).tag($0) }
                }
                .pickerStyle(.segmented).labelsHidden()
                if brief.kind != .ladder { Toggle("Final round", isOn: $brief.final) }
            }
            .listRowBackground(t.plum)
            Section {
                TextField("Our trip to Maine. Nothing scary.", text: $brief.notes, axis: .vertical).lineLimit(2...5)
                    .accessibilityLabel("Anything to include or avoid")
            } header: { Text("Anything to include or avoid") } footer: {
                Note("This text and the topics are sent to \(ai), so leave out private things.")
            }
            .listRowBackground(t.plum)
            Section {
                Button(brief.kind == .ladder ? "Make the game" : "Suggest categories", action: go)
                    .buttonStyle(.chunky(.gold)).disabled(maker.leftToday == 0).padding(.vertical, 4)
            } footer: {
                Note(maker.leftToday > 0 ? "\(maker.leftToday) more today."
                    : "That's today's limit. It can be raised in Settings, AI assistants.")
            }
            .listRowBackground(t.plum)
        }
        .scrollDismissesKeyboard(.interactively)
        .task { if let f = try? await session.api.makeForm() { brief.fill(f) } }
        .onChange(of: inTopics) { _, now in if !now { Task { await checkTopics() } } }
    }

    private var ai: String { maker.ai.isEmpty ? "the AI" : maker.ai }
    private func add() { brief.add(newName); newName = "" }

    private func go() {
        missing = brief.missingAge.map { "How old is \($0)? Pick an age, or untick them." }
        guard missing == nil else { return }
        let b = brief
        call { try await $0.startMaking(b) }
    }

    private func checkTopics() async {
        var found: String?
        for topic in brief.topicList.prefix(12) {
            found = try? await session.api.narrow(topic)
            if found != nil { break }
        }
        nudge = found
    }
}

private struct CheckStyle: ToggleStyle {
    @Environment(\.colors) private var t
    func makeBody(configuration c: Configuration) -> some View {
        Button { c.isOn.toggle() } label: {
            HStack(spacing: 10) {
                Image(systemName: c.isOn ? "checkmark.circle.fill" : "circle").font(.title3).foregroundStyle(c.isOn ? t.gold : t.muted)
                c.label.foregroundStyle(t.cream)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(c.isOn ? .isSelected : [])
    }
}

// MARK: the categories

private struct ChooseCategories: View {
    let maker: MakerState
    let problem: String?
    let call: Call
    @State private var cats: [MakerState.Category]
    @State private var spares: [MakerState.Category]
    @Environment(\.colors) private var t

    init(maker: MakerState, problem: String?, call: @escaping Call) {
        self.maker = maker; self.problem = problem; self.call = call
        _cats = State(initialValue: maker.categories)
        _spares = State(initialValue: maker.spares)
    }

    var body: some View {
        Form {
            if let problem { Section { Note(problem, bad: true) }.listRowBackground(t.plum) }
            Section {
                ForEach(cats.indices, id: \.self) { i in
                    HStack {
                        VStack(alignment: .leading, spacing: 3) {
                            TextField("Category \(i + 1)", text: Binding(get: { cats[i].name }, set: { new in
                                if new != cats[i].name { cats[i] = .init(name: String(new.prefix(40))) }
                            }))
                            .font(.nunito(17, bold: true)).accessibilityLabel("Category \(i + 1)")
                            if !cats[i].about.isEmpty { Note(cats[i].about) }
                        }
                        if !spares.isEmpty {
                            Button("Swap") { spares.append(cats[i]); cats[i] = spares.removeFirst() }
                                .buttonStyle(.text()).accessibilityLabel("Swap category \(i + 1)")
                        }
                    }
                }
            } header: { Text("The categories") } footer: { Note("Swap or retype any you don't like, then make the game.") }
            .listRowBackground(t.plum)
            Section {
                Button("Make the game") { let names = cats.map(\.name); call { try await $0.write(names) } }
                    .buttonStyle(.chunky(.go)).padding(.top, 4)
                Button("Start over") { call { try await $0.cancelMaking() } }.buttonStyle(.chunky(small: true)).padding(.bottom, 4)
            }
            .listRowSeparator(.hidden)
            .listRowBackground(t.plum)
        }
        .onChange(of: maker.categories) { cats = maker.categories; spares = maker.spares }     // another screen started again
    }
}

// MARK: waiting

private struct Working: View {
    let maker: MakerState
    let cancel: () -> Void
    @Environment(\.colors) private var t

    var body: some View {
        VStack(spacing: 16) {
            ProgressView().controlSize(.large).tint(t.zap)
            Text(maker.step).font(.lilita(22)).foregroundStyle(t.gold).multilineTextAlignment(.center)
            Text(maker.phase == .writing ? "This can take a few minutes. You can close this: the game will be in your list when it's done."
                : "Usually less than a minute.")
                .font(.nunito(15)).foregroundStyle(t.soft).multilineTextAlignment(.center)
            Button("Cancel", action: cancel).buttonStyle(.chunky(small: true, fill: false))
        }
        .padding(24).frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

// MARK: the result

private struct DoneGame: View {
    let state: HostState
    let maker: MakerState
    let problem: String?
    let call: Call
    let play: () -> Void
    @State private var game: SavedGame?
    @State private var warnings: [String] = []
    @State private var failed: String?
    @State private var ask: Ask?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        List {
            Section {
                Text(maker.title ?? "New game").font(.lilita(24)).foregroundStyle(t.gold)
                Note("It's saved in your games. The answers are shown below, so keep this from the players.")
                Button("Play now", action: playNow).buttonStyle(.chunky(.go))
                Button("Make another") { call { try await $0.cancelMaking() } }.buttonStyle(.chunky(small: true)).padding(.bottom, 4)
                if let p = failed ?? problem { Note(p, bad: true) }
                if game == nil, failed == nil { ProgressView() }
            }
            .listRowSeparator(.hidden)
            .listRowBackground(t.plum)
            if !warnings.isEmpty {
                Section("Worth a look") { ForEach(warnings, id: \.self) { Text($0).font(.nunito(14)) } }.listRowBackground(t.plum)
            }
            ForEach(game?.sections ?? []) { s in
                Section(s.title) {
                    ForEach(s.entries, id: \.key) { q in
                        VStack(alignment: .leading, spacing: 8) {
                            EntryView(q: q)
                            Button("Replace this one") { replace(q.key) }.font(.nunito(14, bold: true)).buttonStyle(.text())
                        }
                    }
                }
                .listRowBackground(t.plum)
            }
        }
        .confirms($ask)
        .task(id: maker.gameID) { await load() }
    }

    private func load() async {
        guard let id = maker.gameID else { return }
        do { game = try await session.api.game(id); failed = nil }
        catch is CancellationError { return }
        catch { failed = error.localizedDescription }
        warnings = (try? await session.api.check(id)) ?? []
    }

    private func replace(_ key: String) {
        guard let id = maker.gameID else { return }
        call { try await $0.replace(key, in: id) }
    }

    private func playNow() {
        guard HostScreen(state.game).playing else { return load(onTV: maker.gameID) }
        ask = Ask(title: "Put the new game on the TV?", message: "A game is being played. Scores reset.", button: "Play") { load(onTV: maker.gameID) }
    }

    private func load(onTV id: String?) {
        guard let id else { return }
        Task {
            failed = await session.run(quiet: true) { try await $0.act(.load(id)) }
            guard failed == nil else { return }
            await session.run(quiet: true) { try await $0.cancelMaking() }      // clears the finished job
            play()
        }
    }
}
