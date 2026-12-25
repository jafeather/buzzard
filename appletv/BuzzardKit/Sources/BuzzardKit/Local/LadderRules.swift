import Foundation

// The quiz ladder's rules for playing without a hub: software/buzzard/ladder.py again, in the same
// order and with the same names, minus the hub's buttons (here everything is tapped). RecordingTests
// plays recordings of the Python rules and compares every step, so change the two together.

/// Random picks, so tests can repeat recorded ones.
public protocol Dice: AnyObject {
    /// `n` different positions out of `count`, in random order.
    func pick(_ n: Int, of count: Int) -> [Int]
}

public final class RandomDice: Dice {
    public init() {}
    public func pick(_ n: Int, of count: Int) -> [Int] { Array((0..<count).shuffled().prefix(n)) }
}

public final class LadderRules {
    static let letters = ["A", "B", "C", "D"]
    static let buttons = ["A": "R", "B": "B", "C": "G", "D": "Y"]
    static let screenColors = ["A": "#d32f2f", "B": "#1976d2", "C": "#2e8b37", "D": "#fdd835"]
    static let ladders = [15: [100, 200, 300, 500, 1000, 2000, 4000, 8000, 16000, 32000, 64000, 125_000, 250_000, 500_000, 1_000_000],
                          10: [100, 500, 1000, 5000, 10000, 25000, 50000, 100_000, 500_000, 1_000_000]]
    static let safeLevels = [15: [5, 10], 10: [3, 6]]
    static let lifelineNames = ["fifty_fifty", "ask_family", "swap"]
    static let familyS = 45.0, lockS = 2.0, lockLateS = 4.0

    public struct Question {
        public let level: Int
        public let question: String
        public let answers: [String]            // the right one first
        let raw: [String: Any]

        /// The same question counts as seen whatever its place in the file.
        var key: String { question.lowercased().split(whereSeparator: \.isWhitespace).joined(separator: " ") }
    }

    public let id: String
    public let title: String
    public let levels: Int
    public let questions: [Question]
    let prizes: [Int], safe: [Int]
    public var timerS: Double                   // the question timer; 0: none
    /// Seconds before the next thing appears: step 0 is the question, 1-4 the answers.
    public var pace: ((String, Int) -> Double)?

    public private(set) var started = false
    public private(set) var phase = Phase.question
    public private(set) var joined: String?
    public private(set) var seat: String?
    public private(set) var won = 0
    public private(set) var takeHome = 0
    public private(set) var seen: [String: Double]
    public private(set) var asked = 0
    public private(set) var revision = 0
    public private(set) var shown = 0
    public private(set) var current: Int?       // the question on screen, by its place in `questions`
    /// Which of the question's `answers` each letter shows.
    public private(set) var order: [Int] = []

    private let clock: () -> Double
    private let dice: Dice
    private var level = 1
    private var lifelines = Dictionary(uniqueKeysWithValues: LadderRules.lifelineNames.map { ($0, true) })
    private var used: Set<String> = []
    private var gone: Set<String> = []
    private var selected: String?
    private var outcome: String?
    private var family = false
    private var deadline: Double?
    private var deadlineS = 0.0
    private var left: Double?                   // question time left while its clock is stopped
    private var due: Double?                    // the next step of the show
    private var event: (seq: Int, type: String, player: String?) = (0, "", nil)
    private var message = ""
    public var names: [String: String]

    /// Nil when it isn't a quiz ladder this app can play.
    public init?(_ data: [String: Any], id: String, names: [String: String] = LocalPlayer.colorNames, timerS: Double = 0,
                 seen: [String: Double] = [:], dice: Dice = RandomDice(), clock: @escaping () -> Double = { Date().timeIntervalSince1970 }) {
        guard data["game_type"] as? String == "ladder", let list = data["questions"] as? [[String: Any]] else { return nil }
        levels = data["levels"] as? Int ?? 15
        guard let prizes = Self.ladders[levels], let safe = Self.safeLevels[levels] else { return nil }
        questions = list.compactMap { q in
            guard let level = q["level"] as? Int, let text = q["question"], let right = q["correct"], let wrong = q["wrong"] as? [Any],
                  wrong.count == 3 else { return nil }
            return Question(level: level, question: "\(text)", answers: ["\(right)"] + wrong.map { "\($0)" }, raw: q)
        }
        guard questions.count == list.count, Set(1...levels).isSubset(of: Set(questions.map(\.level))) else { return nil }
        self.prizes = prizes; self.safe = safe
        title = data["title"] as? String ?? "Quiz Ladder"
        self.id = id; self.names = names; self.timerS = timerS; self.seen = seen; self.dice = dice; self.clock = clock
    }

    // MARK: questions

    private func pool(_ level: Int) -> [Int] {
        questions.indices.filter { questions[$0].level == level && !used.contains(questions[$0].key) }
    }

    private var canSwap: Bool { lifelines["swap"] == true && !pool(level).isEmpty }

    private func ask() {
        let pool = pool(level), fresh = pool.filter { seen[questions[$0].key] == nil }
        let i = !fresh.isEmpty ? fresh[dice.pick(1, of: fresh.count)[0]]
            : pool.min { seen[questions[$0].key]! < seen[questions[$1].key]! }!
        used.insert(questions[i].key)
        seen[questions[i].key] = clock()
        current = i
        asked += 1
        order = dice.pick(4, of: 4)
        gone = []; selected = nil; outcome = nil
        stopClock()
        left = nil
        phase = .question; shown = 0
        message = "Question \(level): for \(Money.format(prizes[level - 1]))"
        due = clock() + paced(questions[i].question, 0)
        note("question")
    }

    private func paced(_ text: String, _ step: Int) -> Double { pace?(text, step) ?? Self.defaultPace(text, step) }

    public static func defaultPace(_ text: String, _ step: Int) -> Double {
        step == 0 ? min(4, max(1.5, 0.2 * Double(text.split(whereSeparator: \.isWhitespace).count))) : 0.7
    }

    private func text(_ letter: String) -> String { questions[current!].answers[order[Self.letters.firstIndex(of: letter)!]] }
    private var right: String? { order.firstIndex(of: 0).map { Self.letters[$0] } }

    // MARK: money

    private var banked: Int { won > 0 ? prizes[won - 1] : 0 }
    private var safeAmount: Int { safe.last { $0 <= won }.map { prizes[$0 - 1] } ?? 0 }

    // MARK: the clock

    private func stopClock() { deadline = nil; family = false }

    private func runClock() {
        stopClock()
        if left == nil, timerS > 0 { left = timerS }
        if let left, phase == .choosing {
            deadlineS = max(timerS, left)
            deadline = clock() + left
        }
    }

    private func pauseClock() {
        if let deadline, !family { left = max(0, deadline - clock()) }
        stopClock()
    }

    /// When `tick()` should run next.
    public var nextDue: Double? { started ? due ?? deadline : nil }

    @discardableResult
    public func tick() -> Bool {
        let now = clock()
        guard let d = nextDue, now >= d else { return false }
        switch phase {
        case .question:
            shown += 1
            if shown < 4 {
                due = now + paced(text(Self.letters[shown - 1]), shown)
            } else {
                due = nil
                phase = .choosing
                message = "Press the color of your answer"
                runClock()
            }
        case .locked:
            due = nil
            if selected == right { win() } else { finish("wrong") }
        case .choosing where family:
            message = "Time's up, family! What's your answer?"
            runClock()
            note("family_over")
        case .choosing:
            finish("timeout")
        default:
            due = nil
            stopClock()
        }
        return true
    }

    // MARK: playing

    @discardableResult
    public func join(_ player: String, _ on: Bool = true) -> Bool {
        guard !started, let name = names[player], (joined == player) != on else { return false }
        joined = on ? player : nil
        message = on ? "\(name) is in the hot seat!" : "Who's playing?"
        note(on ? "joined" : "left", player)
        return true
    }

    public func start() {
        guard !started else { return }
        started = true
        seat = joined
        note("start")
        ask()
    }

    private var who: String { seat.flatMap { names[$0] } ?? "You" }

    private func choosing() throws {
        guard started, phase == .choosing else { throw no("no question is waiting for an answer right now") }
    }

    public func answer(_ choice: String) throws {
        try choosing()
        guard Self.letters.contains(choice) else { throw no("choice must be A, B, C or D") }
        guard !gone.contains(choice) else { throw no("\(choice) was taken away by 50:50") }
        guard choice != selected else { return }
        selected = choice
        message = "\(choice): final answer?"
        note("select", Self.buttons[choice])
    }

    public func lock() throws {
        try choosing()
        guard let selected else { throw no("choose an answer first") }
        stopClock()
        phase = .locked
        due = clock() + (level > levels * 2 / 3 ? Self.lockLateS : Self.lockS)
        message = "\(selected), locked in…"
        note("lock", Self.buttons[selected])
    }

    private func win() {
        won = level
        outcome = "right"; phase = .result
        takeHome = banked
        let top = won == levels, safeNow = safe.contains(won)
        message = "Yes! \(Money.format(banked))" + (top ? "!" : safeNow ? ", and that's safe!" : "")
        note(top ? "top" : safeNow ? "safe" : "correct", seat)
    }

    private func finish(_ how: String) {
        stopClock()
        due = nil
        outcome = how; phase = .result
        takeHome = how == "wrong" ? safeAmount : banked
        let was = "It was \(right!), \(text(right!))."
        message = how == "wrong" ? was : how == "timeout" ? "Time's up! \(was)" : "\(who) walked away. \(was)"
        note(how, seat)
    }

    public func next() throws {
        guard started, phase == .result else { throw no("there's no result on screen to go on from") }
        if outcome == "right", won < levels {
            level = won + 1
            ask()
            return
        }
        phase = .done
        message = "\(who) \(seat == nil ? "go" : "goes") home with \(Money.format(takeHome))"
        note(takeHome > 0 ? "done" : "over", seat)
    }

    public func lifeline(_ kind: String) throws {
        try choosing()
        guard Self.lifelineNames.contains(kind) else { throw no("lifeline must be one of \(Self.lifelineNames.joined(separator: ", "))") }
        guard lifelines[kind] == true else { throw no("that lifeline has been used") }
        guard kind != "swap" || canSwap else { throw no("this game has no spare question at this level to swap in") }
        lifelines[kind] = false
        switch kind {
        case "swap":
            ask()
            message = "A new question!"
        case "fifty_fifty":
            if !family { runClock() }
            let wrong = Self.letters.filter { $0 != right }
            gone = Set(dice.pick(2, of: 3).map { wrong[$0] })
            if let s = selected, gone.contains(s) { selected = nil }
            message = "Two wrong answers are gone"
        default:
            pauseClock()
            family = true
            deadlineS = Self.familyS
            deadline = clock() + Self.familyS
            message = "Ask the family! Talk it over"
        }
        note("lifeline")
    }

    public func walkAway() throws {
        try choosing()
        finish("walked")
    }

    public func skip() throws {
        guard started, phase == .question || phase == .choosing else { throw no("there's no question on screen to skip") }
        guard !pool(level).isEmpty else {
            throw no("there's no spare question at this level. Lock in any answer; if it's marked wrong, count it as right and the climb goes on")
        }
        ask()
    }

    public func acceptAnswer() throws {
        guard started, phase == .result || phase == .done, outcome == "wrong" || outcome == "timeout" else {
            throw no("only an answer that was just marked wrong, or ran out of time, can be counted as right")
        }
        revision += 1
        win()
    }

    private func note(_ type: String, _ player: String? = nil) { event = (event.seq + 1, type, player) }
    private func no(_ why: String) -> HubError { .refused(why) }

    // MARK: for LocalHub

    /// What's on screen to be read aloud: the question (step 0), then the answer that just appeared.
    /// `moment` changes with it; `name` is the hub's name for the recording ("q3", "q3-0").
    public var reading: (moment: [Int], name: String, text: String)? {
        guard started, let current, phase == .question || phase == .choosing else { return nil }
        guard shown > 0 else { return ([asked, 0], "q\(current)", spoken) }
        return ([asked, shown], recording(shown)!, text(Self.letters[shown - 1]))
    }

    /// The hub's name for the recording of a step (0: the question, 1-4: the answers).
    public func recording(_ step: Int) -> String? {
        current.map { step == 0 ? "q\($0)" : "q\($0)-\(order[step - 1])" }
    }

    /// What to read for the question: its own `say` when it has one.
    public var spoken: String { current.map { Self.spoken(questions[$0]) } ?? "" }
    static func spoken(_ q: Question) -> String {
        let say = (q.raw["say"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        return say.isEmpty ? q.question : say
    }

    /// The state as the hub sends it (docs/tv-protocol.md), without the parts that aren't the rules'.
    public func snapshot() -> [String: Any] {
        func or(_ v: Any?) -> Any { v ?? NSNull() }
        let playing = started ? seat : nil
        var ladder: [String: Any] = [
            "level": level, "levels": levels, "won": won, "prizes": prizes, "safe": safe, "prize": prizes[level - 1],
            "banked": banked, "safe_amount": safeAmount, "take_home": takeHome, "seat": or(seat), "asked": asked,
            "question": or(current.map { questions[$0].question }),
            "choices": current == nil ? [] : Self.letters.map {
                ["id": $0, "button": Self.buttons[$0]!, "color": Self.screenColors[$0]!, "text": text($0), "gone": gone.contains($0)] as [String: Any]
            },
            "shown": shown, "selected": or(selected), "correct": or(right), "outcome": or(outcome), "lifelines": lifelines,
            "can_swap": canSwap, "spare": !pool(level).isEmpty, "menu": false, "walk_armed": false, "family": family,
            "deadline_s": or(deadline == nil ? nil : deadlineS),
        ]
        if let current { ladder.merge(refs(questions[current].raw)) { $1 } }
        return [
            "game_type": "ladder", "game_id": id, "title": title, "phase": phase.rawValue, "started": started, "message": message,
            "players": LocalPlayer.ids.map {
                ["id": $0, "name": names[$0] ?? $0, "color": LocalPlayer.colors[$0]!,
                 "score": $0 == playing ? takeHome : 0,
                 "handicap_ms": 0, "joined": joined == $0, "playing": $0 == playing] as [String: Any]
            },
            "deadline": or(deadline), "leaders": phase == .done ? [seat].compactMap { $0 } : [],
            "event": ["seq": event.seq, "type": event.type, "player": or(event.player)], "ladder": ladder,
        ]
    }
}

/// A question's or clue's sources, picture and note (refs.py).
func refs(_ q: [String: Any]) -> [String: Any] {
    var out: [String: Any] = [:]
    if let s = q["sources"] as? [Any], !s.isEmpty { out["sources"] = s.map { $0 is String ? ["url": $0] : $0 } }
    for k in ["image", "note"] { if let v = q[k] as? String, !v.isEmpty { out[k] = v } }
    return out
}

/// The four players, by the color of their button on a hub.
public enum LocalPlayer {
    public static let ids = ["R", "G", "B", "Y"]
    public static let colors = ["R": "#e53935", "G": "#43a047", "B": "#1e88e5", "Y": "#fdd835"]
    public static let colorNames = ["R": "Red", "G": "Green", "B": "Blue", "Y": "Yellow"]
}
