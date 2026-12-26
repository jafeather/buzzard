import Foundation

// The board game's rules for playing without a hub: software/buzzard/engine.py and jeopardy.py again, in
// the same order and with the same names. Buzzing in is touching a pad on the screen. Left out, because
// nothing in the app uses them without a hub: the catch-up handicap, fixing results, and score changes.
// RecordingTests plays recordings of the Python rules and compares every step, so change the two together.

/// Who pressed first. Times are nanoseconds on one clock, taken when the finger came down.
struct Buzzer {
    enum State { case closed, open, decided }

    static let ms = 1_000_000
    var earlyPenalty = 250 * ms
    var handicap: [String: Int] = [:]           // nanoseconds
    var sittingOut: Set<String> = []
    var winner: String?
    var state = State.closed
    private(set) var excluded: Set<String> = []
    private(set) var presses: [(player: String, at: Int)] = []
    private var penaltyUntil: [String: Int] = [:]

    enum Press { case early, accepted, ignored }

    mutating func newClue() {
        state = .closed
        excluded = []; penaltyUntil = [:]; presses = []; winner = nil
    }

    mutating func open() { state = .open; presses = []; winner = nil }

    mutating func press(_ player: String, _ at: Int) -> Press {
        guard LocalPlayer.ids.contains(player), !sittingOut.contains(player) else { return .ignored }
        if state == .closed {                   // before buzzing opens: locked out briefly
            penaltyUntil[player] = at + earlyPenalty
            return .early
        }
        guard state == .open, !excluded.contains(player), at >= penaltyUntil[player] ?? 0,
              !presses.contains(where: { $0.player == player }) else { return .ignored }
        presses.append((player, at))
        return .accepted
    }

    /// When the best press so far wins, if nobody with a smaller delay gets ahead of it.
    var decidedAt: Int? {
        state == .open ? presses.map { $0.at + (handicap[$0.player] ?? 0) }.min() : nil
    }

    mutating func resolve(_ now: Int) -> String? {
        guard let at = decidedAt, now >= at else { return nil }
        winner = presses.first { $0.at + (handicap[$0.player] ?? 0) == at }!.player
        state = .decided
        return winner
    }

    /// The winner's answer was wrong. True if anyone can still buzz.
    mutating func wrong() -> Bool {
        if let winner { excluded.insert(winner) }
        winner = nil
        guard LocalPlayer.ids.contains(where: { !excluded.contains($0) && !sittingOut.contains($0) }) else { state = .closed; return false }
        open()
        return true
    }
}

public final class BoardRules {
    struct Clue { let value: Int, clue: String, response: String, raw: [String: Any] }
    struct Category { let name: String, clues: [Clue] }
    struct Final { let category: String, clue: String, response: String, raw: [String: Any]
        enum Clock: String { case off, ready, running, up }
    }
    struct Spot: Hashable { let category: Int, clue: Int }
    struct Outcome { let value: Int, dailyDouble: Bool; var results: [String: Bool] = [:] }

    public let id: String
    public let title: String
    let categories: [Category]
    let final: Final?
    public var names: [String: String]

    private(set) var buzzer = Buzzer()
    public private(set) var started = false
    public private(set) var phase = Phase.board
    public private(set) var joined: Set<String> = []
    public private(set) var active = LocalPlayer.ids
    public private(set) var scores = Dictionary(uniqueKeysWithValues: LocalPlayer.ids.map { ($0, 0) })
    /// Goes up every time buzzing opens, for the buzz-in timer.
    public private(set) var openSeq = 0 { didSet { deadline = nil } }
    /// When the countdown on screen ends: the final's, or to buzz in (set by whoever runs that timer, after each opening).
    public var deadline: Double?
    /// Seconds to write the final answer down; 0: no timer. A running one stays as it is.
    public var finalTimerS: Int
    private let clock: () -> Double
    private var finalClock = Final.Clock.ready
    private var finalClockS = 0
    private(set) var current: Spot?
    let dailyDoubles: Set<Spot>
    private var used: Set<Spot> = []
    private var picker: String?
    private(set) var wager: Int?
    private var finalWagers: [String: Int] = [:]
    private var finalResults: [String: Bool] = [:]
    private var finalists: [String] = []
    private var answerShown = false
    private var outcomes: [Spot: Outcome] = [:]
    private var event: (seq: Int, type: String, player: String?) = (0, "", nil)
    private var message = ""

    /// Nil when it isn't a board game this app can play.
    public init?(_ data: [String: Any], id: String, names: [String: String] = LocalPlayer.colorNames, finalTimerS: Int = 30, dice: Dice = RandomDice(),
                 clock: @escaping () -> Double = { Date().timeIntervalSince1970 }) {
        guard data["game_type"] as? String ?? "jeopardy" == "jeopardy", let list = data["categories"] as? [[String: Any]], !list.isEmpty else { return nil }
        categories = list.compactMap { c in
            guard let name = c["name"], let clues = c["clues"] as? [[String: Any]], !clues.isEmpty else { return nil }
            let good = clues.compactMap { q -> Clue? in
                guard let clue = q["clue"], let response = q["response"], let value = Self.int(q["value"]), value > 0 else { return nil }
                return Clue(value: value, clue: "\(clue)", response: "\(response)", raw: q)
            }
            return good.count == clues.count ? Category(name: "\(name)", clues: good) : nil
        }
        guard categories.count == list.count else { return nil }
        if let f = data["final"] as? [String: Any] {
            guard let category = f["category"], let clue = f["clue"], let response = f["response"] else { return nil }
            final = Final(category: "\(category)", clue: "\(clue)", response: "\(response)", raw: f)
        } else { final = nil }
        title = data["title"] as? String ?? "Board game"
        self.id = id; self.names = names; self.finalTimerS = finalTimerS; self.clock = clock

        let cats = categories
        let spots = cats.indices.flatMap { c in cats[c].clues.indices.map { Spot(category: c, clue: $0) } }
        let flagged = spots.filter { cats[$0.category].clues[$0.clue].raw["daily_double"] as? Bool == true }
        let pool = spots.filter { $0.clue > 0 }, n = min(Self.int(data["daily_doubles"]) ?? 1, pool.count)
        dailyDoubles = Set(!flagged.isEmpty ? flagged : n > 0 ? dice.pick(n, of: pool.count).map { pool[$0] } : [])
    }

    private static func int(_ v: Any?) -> Int? { (v as? NSNumber)?.intValue ?? (v as? String).flatMap(Int.init) }

    private var clue: Clue? { current.map { categories[$0.category].clues[$0.clue] } }
    private var allUsed: Bool { used.count == categories.map(\.clues.count).reduce(0, +) }
    private var maxClueValue: Int { categories.flatMap(\.clues).map(\.value).max()! }
    private func maxWager(_ p: String) -> Int { max(scores[p]!, maxClueValue) }
    public var leaders: [String] {
        let top = active.map { scores[$0]! }.max()
        return active.filter { scores[$0] == top }
    }

    /// A head start for the others: this player's buzzes count this much later.
    public func setHandicap(_ p: String, ms: Int) { buzzer.handicap[p] = max(0, ms) * Buzzer.ms }

    // MARK: the title screen

    public func join(_ player: String, _ on: Bool = true) {
        guard !started, LocalPlayer.ids.contains(player), joined.contains(player) != on else { return }
        if on { joined.insert(player) } else { joined.remove(player) }
        message = on ? "\(name(player)) is in!" : "\(name(player)) is sitting out"
        note(on ? "joined" : "left", player)
    }

    /// Only players who joined play; all, if nobody did.
    public func start() {
        guard !started else { return }
        if !joined.isEmpty { active = LocalPlayer.ids.filter(joined.contains) }
        buzzer.sittingOut = Set(LocalPlayer.ids).subtracting(active)
        started = true
        message = ""
        note("start")
    }

    // MARK: a clue

    public func select(_ category: Int, _ clue: Int) {
        let spot = Spot(category: category, clue: clue)
        guard phase == .board, categories.indices.contains(category), categories[category].clues.indices.contains(clue), !used.contains(spot) else { return }
        started = true
        current = spot
        buzzer.newClue()
        wager = nil
        answerShown = false
        if dailyDoubles.contains(spot) {
            phase = .ddWager
            message = "Daily Double! \(picker.map(name) ?? "Host: choose a player")"
            note("daily_double", picker)
        } else {
            phase = .reading
            message = "Host is reading… wait for the light!"
        }
    }

    public func dailyDouble(_ player: String, _ amount: Int) throws {
        guard phase == .ddWager else { throw no("no Daily Double waiting for a wager") }
        let top = maxWager(player)
        guard (5...max(5, top)).contains(amount), amount <= top else { throw no("wager must be between 5 and \(top)") }
        wager = amount
        buzzer.winner = player; buzzer.state = .decided
        phase = .answering
        message = "\(name(player)) wagers \(amount)"
    }

    public func open() {
        guard phase == .reading else { return }
        buzzer.open()
        phase = .open
        openSeq += 1
        message = "Buzz in!"
        note("open")
    }

    /// A finger on a player's pad, at a time in nanoseconds.
    public func press(_ player: String, _ at: Int) {
        guard started, phase == .reading || phase == .open else { return }
        if buzzer.press(player, at) == .early {
            message = "\(name(player)) buzzed too early!"
            note("early", player)
        }
    }

    /// When `resolve` has something to decide.
    public var decidedAt: Int? { phase == .open ? buzzer.decidedAt : nil }

    public func resolve(_ now: Int) {
        guard let winner = buzzer.resolve(now) else { return }
        phase = .answering
        message = "\(name(winner))!"
        note("buzz", winner)
    }

    private func outcome() -> Outcome {
        outcomes[current!] ?? Outcome(value: wager ?? clue!.value, dailyDouble: dailyDoubles.contains(current!))
    }

    public func judge(_ correct: Bool) {
        guard phase == .answering, let p = buzzer.winner else { return }
        let value = wager ?? clue!.value
        var o = outcome()
        o.results[p] = correct
        outcomes[current!] = o
        scores[p]! += correct ? value : -value
        if correct {
            picker = p
            showAnswer("\(name(p)) is right! +\(value)")
            note("correct", p)
        } else if wager != nil {                // nobody else can answer a Daily Double
            showAnswer("\(name(p)) −\(value)")
            note("wrong", p)
        } else {
            note("wrong", p)
            if buzzer.wrong() {
                phase = .open
                openSeq += 1
                message = "\(name(p)) −\(value). Anyone else?"
            } else {
                showAnswer("\(name(p)) −\(value). Nobody got it.")
            }
        }
    }

    private func showAnswer(_ text: String) { phase = .reveal; answerShown = true; message = text }

    /// Nobody buzzed in time. The answer stays hidden until someone asks for it.
    public func timeout() {
        guard phase == .open, buzzer.presses.isEmpty else { return }
        buzzer.state = .closed
        phase = .reveal
        answerShown = false
        message = "Time's up!"
        note("timeout")
    }

    public func reveal() {
        switch phase {
        case .reading, .open, .answering, .ddWager:
            buzzer.state = .closed
            showAnswer("Here's the answer")
        case .reveal where !answerShown:
            showAnswer("Here's the answer")
        default: break
        }
    }

    public func board() {
        guard phase == .reveal, let spot = current else { return }
        outcomes[spot] = outcome()
        used.insert(spot)
        current = nil
        wager = nil
        buzzer.newClue()
        if !allUsed {
            phase = .board; message = ""
        } else if final != nil {
            finalists = active.filter { scores[$0]! > 0 }
            if finalists.isEmpty { finalists = active }
            phase = .finalWager
            message = "Final round! Make your wagers"
            note("final")
        } else {
            finish()
        }
    }

    // MARK: the final

    public func finalWager(_ player: String, _ amount: Int) throws {
        guard phase == .finalWager else { throw no("not taking final wagers right now") }
        guard finalists.contains(player) else { throw no("\(name(player)) isn't in the final round") }
        let top = max(scores[player]!, 0)
        guard (0...top).contains(amount) else { throw no("wager must be between 0 and \(top)") }
        finalWagers[player] = amount
    }

    public func finalClue() {
        guard phase == .finalWager else { return }
        for p in finalists where finalWagers[p] == nil { finalWagers[p] = 0 }
        phase = .finalClue
        deadline = nil
        message = "Write down your answers!"
    }

    /// The final's timer: ready while the clue is being read out.
    private var finalTimerNow: Final.Clock { finalClock == .ready && finalTimerS <= 0 ? .off : finalClock }
    public var finalTimerReady: Bool { phase == .finalClue && finalTimerNow == .ready && finalResults.isEmpty }

    /// Starts the time to write the answer down. Again: starts it over.
    public func finalTimer() throws {
        guard phase == .finalClue else { throw no("the timer starts once the final clue is showing") }
        guard finalResults.isEmpty else { throw no("the answers are already being judged") }
        guard finalTimerS > 0 else { throw no("the final round's timer is off (settings: final_timer_s)") }
        (finalClock, finalClockS) = (.running, finalTimerS)
        deadline = clock() + Double(finalTimerS)
        message = "Write down your answers!"
    }

    /// When `tick` has something to do.
    public var nextDue: Double? { phase == .finalClue ? deadline : nil }

    /// The final's time is up.
    public func tick() {
        guard let due = nextDue, clock() >= due else { return }
        (finalClock, deadline) = (.up, nil)
        message = "Time's up!"
        note("timeout")
    }

    /// The hub's host button.
    func hostButton() {
        if !started { start() } else if phase == .finalClue { if finalTimerReady { try? finalTimer() } } else { open() }
    }

    public func finalJudge(_ player: String, _ correct: Bool) throws {
        guard phase == .finalClue else { throw no("final answers aren't being judged right now") }
        guard finalists.contains(player) else { throw no("\(name(player)) isn't in the final round") }
        finalResults[player] = correct
        if finalClock == .running { (finalClock, deadline) = (.up, nil) }       // everyone was done early
        guard finalResults.count == finalists.count else { return }
        for (p, right) in finalResults { scores[p]! += right ? finalWagers[p]! : -finalWagers[p]! }
        finish()
    }

    private func finish() {
        phase = .done
        let lead = leaders
        message = lead.map(name).joined(separator: " & ") + (lead.count == 1 ? " wins!" : " win!")
        note("done", lead[0])
    }

    private func name(_ p: String) -> String { names[p] ?? p }
    private func note(_ type: String, _ player: String? = nil) { event = (event.seq + 1, type, player) }
    private func no(_ why: String) -> HubError { .refused(why) }

    // MARK: for LocalHub

    /// What's on screen to be read aloud. `moment` changes with it; `name` is the hub's name for the recording.
    public var reading: (moment: [Int], name: String, text: String)? {
        if let spot = current, phase == .reading || phase == .answering && wager != nil {
            return ([0, spot.category, spot.clue], "c\(spot.category)-\(spot.clue)", Self.spoken(clue!.raw, clue!.clue))
        }
        guard let final else { return nil }
        if phase == .finalWager { return ([1], "final_category", "The final category is: \(final.category)") }
        return phase == .finalClue ? ([2], "final", Self.spoken(final.raw, final.clue)) : nil
    }

    /// Everything there is to read, the cheap clues first.
    var texts: [(String, String)] {
        let rows = categories.map(\.clues.count).max() ?? 0
        let clues = (0..<rows).flatMap { q in categories.indices.filter { categories[$0].clues.indices.contains(q) }.map { c in
            ("c\(c)-\(q)", Self.spoken(categories[c].clues[q].raw, categories[c].clues[q].clue)) } }
        return clues + (final.map { [("final_category", "The final category is: \($0.category)"), ("final", Self.spoken($0.raw, $0.clue))] } ?? [])
    }

    private static func spoken(_ q: [String: Any], _ text: String) -> String {
        let say = (q["say"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        return say.isEmpty ? text : say
    }

    /// The state as the hub sends it (docs/tv-protocol.md), without the parts that aren't the rules'.
    public func snapshot() -> [String: Any] {
        func or(_ v: Any?) -> Any { v ?? NSNull() }
        return [
            "game_type": "jeopardy", "game_id": id, "title": title, "phase": phase.rawValue, "started": started,
            "answer_shown": answerShown, "message": message,
            "catch_up": ["on": false, "threshold": 2500, "step_ms": 100, "cap_ms": 400] as [String: Any],
            "categories": categories.indices.map { c in
                ["name": categories[c].name, "clues": categories[c].clues.indices.map { q in
                    let spot = Spot(category: c, clue: q)
                    var out: [String: Any] = ["value": categories[c].clues[q].value, "used": used.contains(spot)]
                    if let o = outcomes[spot] { out["outcome"] = ["value": o.value, "dd": o.dailyDouble, "results": o.results] as [String: Any] }
                    return out
                }] as [String: Any]
            },
            "current": or(current.map { [$0.category, $0.clue] }),
            "clue": or(clue.map { q in
                refs(q.raw).merging(["value": q.value, "clue": q.clue, "response": q.response, "daily_double": dailyDoubles.contains(current!)]) { $1 }
            }),
            "wager": or(wager), "picker": or(picker),
            "players": LocalPlayer.ids.map { p in
                ["id": p, "name": name(p), "color": LocalPlayer.colors[p]!, "score": scores[p]!,
                 "handicap_ms": (buzzer.handicap[p] ?? 0) / Buzzer.ms, "catch_up_ms": 0, "excluded": buzzer.excluded.contains(p),
                 "joined": joined.contains(p), "playing": active.contains(p), "max_wager": maxWager(p)] as [String: Any]
            },
            "winner": or(buzzer.winner), "deadline": or(phase == .open || phase == .finalClue ? deadline : nil),
            "final": or(final.map { f in
                refs(f.raw).merging(["category": f.category, "clue": f.clue, "response": f.response, "finalists": finalists,
                                     "wagers": finalWagers, "results": finalResults, "timer": finalTimerNow.rawValue,
                                     "timer_s": finalClock == .ready ? finalTimerS : finalClockS]) { $1 }
            }),
            "leaders": phase == .done ? leaders : [],
            "event": ["seq": event.seq, "type": event.type, "player": or(event.player)] as [String: Any], "corrections": [Any](),
        ]
    }
}
