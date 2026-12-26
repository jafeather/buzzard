import BuzzardKit
import SwiftUI

// The Play screen's less common moments: wagers, the final round, the quiz ladder, and fixing a
// result after the fact.

/// A whole number typed by the host. Empty is nil.
struct NumberField: View {
    let title: String
    @Binding var value: Int?
    var body: some View {
        TextField(title, text: Binding(get: { value.map(String.init) ?? "" },
                                       set: { value = Int($0.filter(\.isNumber).prefix(7)) }))
            .keyboardType(.numberPad)
            .textFieldStyle(.roundedBorder)
    }
}

struct DailyDoublePanel: View {
    let game: GameState
    @State private var player: String?
    @State private var amount: Int?
    @Environment(HostSession.self) private var session

    var body: some View {
        let who = game.player(player) ?? game.player(game.picker) ?? game.players.first(where: \.playing)
        Panel(title: "Daily Double") {
            Picker("Player", selection: Binding(get: { who?.id ?? "" }, set: { player = $0 })) {
                ForEach(game.players.filter(\.playing)) { Text($0.name).tag($0.id) }
            }
            .pickerStyle(.segmented)
            HStack(spacing: 10) {
                NumberField(title: "Wager", value: $amount)
                Button("Lock wager") {
                    if let who, let amount { hideKeyboard(); session.act(.dailyDouble(who.id, amount)) }
                }
                .buttonStyle(.chunky(.gold, small: true, fill: false)).disabled(amount == nil)
            }
            if let who { Note("\(who.name) can wager 5 to \(Money.format(who.maxWager)).") }
        }
    }
}

/// Each finalist's wager, then the clue.
struct FinalWagersView: View {
    let game: GameState
    @State private var typed: [String: Int] = [:]
    @FocusState private var editing: String?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        let f = game.final, players = game.players.filter { f?.finalists.contains($0.id) == true }
        Panel(title: "Final wagers") {
            Note("Get each wager privately (0 to their score), then show the clue.")
            ForEach(players) { p in
                HStack(spacing: 10) {
                    Dot(color: p.color)
                    Text(p.name).lineLimit(1).frame(maxWidth: .infinity, alignment: .leading)
                    NumberField(title: "0 to \(max(p.score, 0))",
                                value: Binding(get: { typed[p.id] ?? f?.wagers[p.id] }, set: { typed[p.id] = $0 }))
                        .focused($editing, equals: p.id)
                        .frame(maxWidth: 130)
                    Image(systemName: "checkmark.circle.fill").foregroundStyle(t.zap)
                        .opacity(f?.wagers[p.id] != nil && !unsent(p.id) ? 1 : 0)
                }
            }
            if let s = game.settings.finalTimerS {
                HubSlider(title: "Time to answer", value: s, range: 0...120, step: 5, label: { $0 == 0 ? "no timer" : "\($0) s" }) {
                    await session.send(.settings("final_timer_s", .int($0)))
                }
            }
            Button("Show final clue") {
                hideKeyboard()
                Task {
                    for p in players {
                        if !(await sendWager(p.id)) { return }
                    }
                    session.act(.finalClue)
                }
            }
            .buttonStyle(.chunky(.go))
        }
        .onChange(of: editing) { old, _ in
            if let old { Task { _ = await sendWager(old) } }
        }
    }

    private func unsent(_ p: String) -> Bool { typed[p] != nil && typed[p] != game.final?.wagers[p] }

    /// Sends a typed wager the hub doesn't have yet. False if the hub refused it.
    private func sendWager(_ p: String) async -> Bool {
        guard unsent(p), let amount = typed[p] else { return true }
        return await session.send(.finalWager(p, amount))
    }
}

/// The time to write the final answer down.
struct FinalTimerView: View {
    let final: Final
    let deadline: Double?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        Panel(title: "Timer") {
            if final.timer == .ready {
                Note("Read the clue out, then start the timer. If the TV reads it, the timer starts by itself.")
                Button("Start the timer (\(final.timerS) s)") { session.act(.finalTimer) }.buttonStyle(.chunky(.go))
            } else {
                HStack {
                    TimelineView(.periodic(from: .now, by: 0.25)) { tl in
                        let left = deadline.map { $0 - tl.date.timeIntervalSince1970 } ?? 0
                        Text(left > 0 ? "\(Countdown.clock(left)) left" : "Time's up!").font(.lilita(22)).foregroundStyle(t.gold)
                    }
                    Spacer()
                    Button("Start over") { session.act(.finalTimer) }.buttonStyle(.chunky(small: true, fill: false))
                }
            }
        }
    }
}

/// Judging the final answers; after the game, tap one to correct it.
struct FinalResultsView: View {
    let game: GameState
    let ask: (Ask) -> Void
    @Environment(HostSession.self) private var session

    var body: some View {
        let f = game.final, over = game.phase == .done
        let players = game.players.filter { over ? f?.results[$0.id] != nil : f?.finalists.contains($0.id) == true }
        Panel(title: "Final answers") {
            Note(over ? "Tap a result to fix it." : "Read each answer, then mark it.")
            ForEach(players) { p in
                HStack(spacing: 10) {
                    Dot(color: p.color)
                    VStack(alignment: .leading) {
                        Text(p.name).lineLimit(1)
                        Note("wagered \(Money.format(f?.wagers[p.id] ?? 0))")
                    }
                    Spacer()
                    if let right = f?.results[p.id] {
                        if over {
                            Button(right ? "✓ Right" : "✗ Wrong") { flip(p, to: !right) }
                                .buttonStyle(.chunky(right ? .right : .wrong, small: true, fill: false))
                        } else {
                            Text(right ? "✓ right" : "✗ wrong").font(.nunito(16, bold: true))
                        }
                    } else {
                        Button("✓") { session.act(.finalJudge(p.id, true)) }
                            .buttonStyle(.chunky(.right, small: true, fill: false)).accessibilityLabel("\(p.name) is right")
                        Button("✗") { session.act(.finalJudge(p.id, false)) }
                            .buttonStyle(.chunky(.wrong, small: true, fill: false)).accessibilityLabel("\(p.name) is wrong")
                    }
                }
            }
        }
    }

    private func flip(_ p: Player, to right: Bool) {
        ask(Ask(title: "Change \(p.name)'s final answer to \(right ? "right" : "wrong")?",
                message: "Scores and the leaderboard update.", button: "Change it") { session.act(.finalRejudge(p.id, right)) })
    }
}

/// The quiz ladder: choose and lock the player's answer, lifelines, and mistakes.
struct LadderPanel: View {
    let game: GameState
    let controls: LadderControls
    let ask: (Ask) -> Void
    let check: (HostScreen.Checkable) -> Void
    @State private var peeking: Int?            // the question whose answer the host asked to see
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        let l = controls, asked = game.ladder?.asked, over = l.over || game.phase == .done
        let shown = over || (asked != nil && peeking == asked)
        VStack(spacing: 10) {
            if !l.answers.isEmpty {
                LazyVGrid(columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible())], spacing: 10) {
                    ForEach(l.answers) { a in answer(a) }
                }
            }
            if shown, let right = l.rightAnswer {
                Text("Right answer: \(right)").font(.nunito(17, bold: true)).foregroundStyle(t.zap)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            if game.phase == .done {
                if l.canAccept {
                    acceptButton("Count question \(game.ladder?.level ?? 0) as right and go on")
                }
            } else if l.over {
                Button(l.nextTitle) { session.act(.next) }.buttonStyle(.chunky(.go))
                if l.canAccept { acceptButton("Count it as right") }
            } else {
                Button(l.lockTitle) { session.act(.lock) }.buttonStyle(.chunky(.go)).disabled(!l.canLock)
                HStack(spacing: 10) {
                    Button(shown ? "Hide the answer" : "Show me the answer") { peeking = shown ? nil : asked }
                        .buttonStyle(.chunky(small: true))
                    Button("Walk away: \(Money.format(l.banked))") {
                        ask(Ask(title: "Walk away with \(Money.format(l.banked))?", message: "That ends the climb.",
                                button: "Walk away") { session.act(.walkAway) })
                    }
                    .buttonStyle(.chunky(.gold, small: true)).disabled(!l.canWalk)
                }
            }
            if shown, let c = l.check {
                Button("Check: sources") { check(c) }.buttonStyle(.chunky(small: true))
            }
            if !over {
                Panel(title: "Lifelines") {
                    HStack(spacing: 8) {
                        ForEach(l.lifelines) { x in
                            Button(x.title) { session.act(.lifeline(x.id)) }.buttonStyle(.chunky(small: true)).disabled(!x.enabled)
                        }
                    }
                    Note(l.status)
                    Button(l.canSkip ? "Bad question? Skip it" : "No spare question to skip to") {
                        ask(Ask(title: "Throw out this question?", message: "Another one at the same level is asked. No lifeline is used.",
                                button: "Skip it") { session.act(.skip) })
                    }
                    .buttonStyle(.chunky(small: true)).disabled(!l.canSkip)
                }
            }
        }
    }

    private func acceptButton(_ title: String) -> some View {
        Button(title) {
            ask(Ask(title: "Count that answer as right?", message: "The climb goes on.", button: "Count it") { session.act(.acceptAnswer) })
        }
        .buttonStyle(.chunky(small: true))
    }

    private func answer(_ a: LadderControls.Answer) -> some View {
        let shape = RoundedRectangle(cornerRadius: 13)
        return Button { session.act(.answer(a.id)) } label: {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(a.id).font(.lilita(19))
                Text(a.text).font(.nunito(16, bold: true)).multilineTextAlignment(.leading)
                Spacer(minLength: 0)
                if a.right { Image(systemName: "checkmark.circle.fill").font(.title3).accessibilityLabel("Right answer") }
            }
            .foregroundStyle(a.id == "D" ? Color.ink : .white)
            .padding(12)
            .frame(maxWidth: .infinity, minHeight: 56, maxHeight: .infinity)
            .background(Color(hex: a.color), in: shape)
            .overlay(shape.strokeBorder(a.selected || a.right ? Color.white : .ink, lineWidth: a.selected || a.right ? 4 : 2))
            .contentShape(shape)
        }
        .buttonStyle(AsIs())
        .opacity(a.gone ? 0.25 : a.right || a.enabled ? 1 : 0.5)
        .disabled(!a.enabled)
        .accessibilityAddTraits(a.selected ? .isSelected : [])
    }
}

/// No look of its own, not even when it's off.
private struct AsIs: ButtonStyle {
    func makeBody(configuration c: Configuration) -> some View { c.label.opacity(c.isPressed ? 0.7 : 1) }
}

/// Who really answered a clue, and were they right? Scores change by the difference.
struct FixView: View {
    let state: HostState
    @State var fix: ResultFix
    @State private var saving = false
    @State private var problem: String?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        let g = state.game
        NavigationStack {
            Form {
                Section {
                    ForEach(g.players.filter(\.playing)) { p in
                        VStack(alignment: .leading, spacing: 6) {
                            HStack { Dot(color: p.color); Text(p.name).font(.nunito(17, bold: true)) }
                            Picker(p.name, selection: Binding(get: { fix.results[p.id] }, set: { fix.set(p.id, $0) })) {
                                Text("Didn't answer").tag(Bool?.none)
                                Text("Right").tag(Bool?.some(true))
                                Text("Wrong").tag(Bool?.some(false))
                            }
                            .pickerStyle(.segmented)
                        }
                    }
                    if fix.dailyDouble { NumberField(title: "Wager", value: $fix.wager) }
                } header: { Text(title(g)) } footer: {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("Set what really happened for each player. Scores change by the difference.")
                        if fix.stillValid(g) { Text(fix.summary(g)).font(.nunito(15, bold: true)).foregroundStyle(t.cream) }
                        if let problem { Note(problem, bad: true) }
                    }
                }
                .listRowBackground(t.plum)
            }
            .themedForm(t)
            .navigationTitle("Fix result").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) { Button("Save", action: save).disabled(saving) }
            }
        }
        // Another game was loaded, or this one ended: nothing left to fix.
        .onChange(of: fix.stillValid(g)) { _, ok in if !ok { dismiss() } }
    }

    private func title(_ g: GameState) -> String {
        guard fix.stillValid(g) else { return "" }
        let c = g.categories[fix.category]
        return "\(c.name) \(Money.format(c.clues[fix.clue].value))" + (fix.dailyDouble ? " · Daily Double" : "")
    }

    private func save() {
        saving = true
        let action = fix.action
        Task {
            problem = await session.run(quiet: true) { try await $0.act(action) }
            saving = false
            if problem == nil { dismiss() }
        }
    }
}

/// The sources for a clue, or places to look it up.
struct CheckView: View {
    let clue: HostScreen.Checkable
    @Environment(\.colors) private var t
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text(clue.question)
                    Text(clue.answer).font(.nunito(18, bold: true)).foregroundStyle(t.zap)
                }
                .listRowBackground(t.plum)
                if let r = clue.refs, !r.isEmpty {
                    Section("In this game") { ReferencesView(refs: r) }.listRowBackground(t.plum)
                }
                Section(clue.refs?.sources.isEmpty == false ? "Or search" : "No sources in this game. Search") {
                    if let u = clue.wikipedia { Link("Wikipedia", destination: u).buttonStyle(.textRow) }
                    if let u = clue.web { Link("The web", destination: u).buttonStyle(.textRow) }
                }
                .listRowBackground(t.plum)
            }
            .themedForm(t)
            .navigationTitle("Check the answer").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
        .presentationDetents([.medium, .large])
    }
}

/// A clue's note, source links and picture.
struct ReferencesView: View {
    let refs: References

    var body: some View {
        if let note = refs.note { Text(note).font(.nunito(14)) }
        ForEach(refs.sources, id: \.url) { s in
            Link(destination: s.url) {
                Label {
                    VStack(alignment: .leading) {
                        Text(s.title).font(.nunito(14, bold: true))
                        if References.site(s.url) != s.title { Note(References.site(s.url)) }
                    }
                } icon: { Image(systemName: "arrow.up.right.square") }
            }
        }
        if let image = refs.image {
            AsyncImage(url: image) { $0.resizable().scaledToFit() } placeholder: { ProgressView() }
                .frame(maxHeight: 220)
        }
    }
}
