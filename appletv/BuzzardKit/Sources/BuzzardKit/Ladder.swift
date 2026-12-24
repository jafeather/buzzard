import Foundation

// The quiz ladder (`game_type: "ladder"`): one player, four answers, a ladder of prizes. The
// rules for what may be on screen mirror static/ladder-tv.js, and are tested here.

/// `game.ladder` as the hub sends it. It includes the right answer from the start, so the TV's
/// views never get this: they get a `LadderQuestion`, which has it only once there's a result.
public struct LadderState: Decodable, Equatable, Sendable {
    public var level: Int
    public var levels: Int
    public var won: Int
    public var prizes: [Int]
    public var safe: [Int]
    public var banked: Int
    public var takeHome: Int
    public var seat: String?
    public var asked: Int
    public var question: String
    public var choices: [Choice]
    public var shown: Int
    public var selected: String?
    public var correct: String?
    public var outcome: String?
    public var note: String?
    public var lifelines: [String: Bool]
    public var canSwap: Bool
    public var menu: Bool
    public var walkArmed: Bool
    public var family: Bool
    public var deadlineS: Double?
    // For the host.
    public var prize: Int           // what this question is worth
    public var safeAmount: Int      // what a wrong answer takes home
    public var spare: Bool          // there's another question at this level to skip to
    public var refs: References?

    public struct Choice: Decodable, Equatable, Sendable {
        public var id: String
        public var color: String
        public var text: String
        public var gone: Bool
    }

    enum CodingKeys: String, CodingKey {
        case level, levels, won, prizes, safe, banked, seat, asked, question, choices, shown, selected, correct
        case outcome, note, lifelines, menu, family
        case prize, spare, safeAmount = "safe_amount"
        case takeHome = "take_home", canSwap = "can_swap", walkArmed = "walk_armed", deadlineS = "deadline_s"
    }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        level = (try? c.decode(Int.self, forKey: .level)) ?? 1
        prizes = (try? c.decode([Int].self, forKey: .prizes)) ?? []
        levels = (try? c.decode(Int.self, forKey: .levels)) ?? prizes.count
        won = (try? c.decode(Int.self, forKey: .won)) ?? 0
        safe = (try? c.decode([Int].self, forKey: .safe)) ?? []
        banked = (try? c.decode(Int.self, forKey: .banked)) ?? 0
        takeHome = (try? c.decode(Int.self, forKey: .takeHome)) ?? 0
        seat = try? c.decode(String.self, forKey: .seat)
        asked = (try? c.decode(Int.self, forKey: .asked)) ?? 0
        question = (try? c.decode(String.self, forKey: .question)) ?? ""
        choices = (try? c.decode([Choice].self, forKey: .choices)) ?? []
        shown = (try? c.decode(Int.self, forKey: .shown)) ?? choices.count
        selected = try? c.decode(String.self, forKey: .selected)
        correct = try? c.decode(String.self, forKey: .correct)
        outcome = try? c.decode(String.self, forKey: .outcome)
        note = try? c.decode(String.self, forKey: .note)
        lifelines = (try? c.decode([String: Bool].self, forKey: .lifelines)) ?? [:]
        canSwap = (try? c.decode(Bool.self, forKey: .canSwap)) ?? false
        menu = (try? c.decode(Bool.self, forKey: .menu)) ?? false
        walkArmed = (try? c.decode(Bool.self, forKey: .walkArmed)) ?? false
        family = (try? c.decode(Bool.self, forKey: .family)) ?? false
        deadlineS = try? c.decode(Double.self, forKey: .deadlineS)
        prize = (try? c.decode(Int.self, forKey: .prize)) ?? 0
        safeAmount = (try? c.decode(Int.self, forKey: .safeAmount)) ?? 0
        spare = (try? c.decode(Bool.self, forKey: .spare)) ?? false
        refs = try? References(from: d)
    }
}

/// One question on screen, with everything around it.
public struct LadderQuestion: Equatable, Sendable {
    public struct Answer: Equatable, Sendable, Identifiable {
        /// `hidden`: hasn't appeared yet. `gone`: taken away by 50:50. `faded`: not the chosen one.
        public enum Look: Equatable, Sendable { case hidden, plain, faded, gone, chosen, locked, wrong, right }
        public var id: String           // "A"…"D"
        public var color: String
        public var text: String         // empty while hidden or gone
        public var look: Look
    }

    public struct Rung: Equatable, Sendable, Identifiable {
        public enum Look: Equatable, Sendable { case won, now, safe, plain }
        public var id: Int              // the level, from 1
        public var prize: Int
        public var safe: Bool
        public var look: Look
    }

    public struct Lifeline: Equatable, Sendable, Identifiable {
        public var id: String           // the answer color that picks it in the menu: "A", "B", "C"
        public var name: String
        public var about: String        // for the menu; says why when it can't be used
        public var usable: Bool
    }

    /// The line under the answers.
    public enum Prompt: Equatable, Sendable {
        case none
        case text(String)
        /// "Press <the color of this answer> again to lock it in". `family`: while they talk.
        case confirm(letter: String, family: Bool)
    }

    public var text: String
    public var note: String?            // a fun fact, only with the result
    public var answers: [Answer]
    public var rungs: [Rung]
    public var lifelines: [Lifeline]
    public var seat: Player?
    public var prompt: Prompt
    public var deadline: Date?
    public var window: Double           // how long the countdown is in all
    public var menu: Bool               // the lifeline menu is up
    public var walkArmed: Bool
    public var banked: Int              // what walking away takes home

    init(_ l: LadderState, _ g: GameState) {
        let over = g.phase == .result
        text = l.question
        note = over ? l.note : nil
        seat = g.player(l.seat)
        deadline = g.deadline.map { Date(timeIntervalSince1970: $0) }
        window = l.deadlineS ?? 0
        menu = l.menu
        walkArmed = l.walkArmed
        banked = l.banked
        answers = l.choices.enumerated().map { i, c in
            let look: Answer.Look
            if i >= l.shown { look = .hidden }
            else if over && c.id == l.correct { look = .right }
            else if over && c.id == l.selected && l.outcome == "wrong" { look = .wrong }
            else if c.gone { look = .gone }
            else if over { look = .faded }
            else if c.id == l.selected { look = g.phase == .locked ? .locked : .chosen }
            else { look = l.selected == nil ? .plain : .faded }
            return Answer(id: c.id, color: c.color, text: look == .hidden || look == .gone ? "" : c.text, look: look)
        }
        rungs = l.prizes.enumerated().map { i, prize in
            let n = i + 1, safe = l.safe.contains(n)
            return Rung(id: n, prize: prize, safe: safe,
                        look: n <= l.won ? .won : n == l.level ? .now : safe ? .safe : .plain)
        }
        func line(_ id: String, _ key: String, _ name: String, _ about: String) -> Lifeline {
            let left = l.lifelines[key] ?? false, spare = key != "swap" || l.canSwap
            return Lifeline(id: id, name: name, about: !left ? "Already used" : spare ? about : "None left at this level",
                            usable: left && spare)
        }
        lifelines = [line("A", "fifty_fifty", "50:50", "Take away two wrong answers"),
                     line("B", "ask_family", "Ask the family", "45 seconds to talk it over"),
                     line("C", "swap", "New question", "A different one, same level")]
        prompt = Self.prompt(l, g, seat)
    }

    private static func prompt(_ l: LadderState, _ g: GameState, _ seat: Player?) -> Prompt {
        let who = seat?.name ?? "You", s = seat == nil ? "" : "s", next = "Press any button to go on"
        switch g.phase {
        case .locked:
            return .text("\(l.selected ?? ""), final answer…")
        case .result:
            switch l.outcome {
            case "right": return .text(l.won >= l.levels ? next : "Press any button for the next question")
            case "wrong":
                let where_ = l.takeHome > 0 ? "Back to the safe level: \(Money.format(l.takeHome))." : "No safe level reached yet: $0."
                return .text("\(where_) \(next)")
            case "timeout": return .text("Time's up! \(who) keep\(s) \(Money.format(l.takeHome)). \(next)")
            default: return .text("\(who) walk\(s) away with \(Money.format(l.takeHome)). \(next)")
            }
        case .choosing:
            if let sel = l.selected { return .confirm(letter: sel, family: l.family) }
            if l.family { return .text("Ask the family! Talk it over, then press a color") }
            if l.choices.contains(where: \.gone) { return .text("Two wrong answers are gone") }
            return .text("Press the color of your answer · host button for lifelines")
        default:
            return .none
        }
    }

    /// Player button colors by answer, for the prompt ("press blue again") and the menu.
    public static let buttons: [String: (name: String, color: String)] = [
        "A": ("red", "#d32f2f"), "B": ("blue", "#1976d2"), "C": ("green", "#2e8b37"), "D": ("yellow", "#fdd835")]
}

/// The end of a climb.
public struct LadderResult: Equatable, Sendable {
    public var seat: Player?
    public var takeHome: Int
    /// "8 right · missed question 9 · 1 lifeline left"
    public var summary: String

    init(_ l: LadderState, _ g: GameState) {
        seat = g.player(l.seat)
        takeHome = l.takeHome
        let left = l.lifelines.values.filter { $0 }.count
        let how = switch l.outcome {
        case "right": "all the way to the top"
        case "wrong": "missed question \(l.level)"
        case "timeout": "ran out of time on question \(l.level)"
        default: "walked away on question \(l.level)"
        }
        summary = "\(l.won) right · \(how) · \(left) lifeline\(left == 1 ? "" : "s") left"
    }
}

extension Sounds {
    /// Sounds only the quiz ladder has (static/sounds.js). `correct`, `wrong`, `timeout` and
    /// `done` are shared with the board game.
    static let ladder: [String: Make] = [
        "question": { s, _ in s.tone(330, 0, 0.18, .triangle, gain: 0.12); s.tone(494, 0.14, 0.3, .triangle, gain: 0.12) },
        "select": { s, f in s.tone(f, 0, 0.14, .triangle, gain: 0.2) },
        "lock": { s, _ in
            s.tone(196, 0, 0.5, .sawtooth, gain: 0.08, slideTo: 98)
            for t in [0.5, 1, 1.5] { s.tone(82, t, 0.16, gain: 0.35); s.tone(73, t + 0.18, 0.16, gain: 0.25) }
        },
        "safe": { s, _ in
            for (i, f) in ([523, 659, 784, 1047] as [Double]).enumerated() { s.tone(f, Double(i) * 0.08, 0.3, .triangle) }
            for (i, f) in ([1319, 1568, 2093] as [Double]).enumerated() { s.tone(f, 0.4 + Double(i) * 0.09, 0.4, .triangle, gain: 0.18) }
        },
        "top": { s, _ in
            for (i, f) in ([523, 523, 659, 784, 659, 784, 1047, 1319, 1568] as [Double]).enumerated() {
                s.tone(f, Double(i) * 0.14, i == 8 ? 1.4 : 0.25, .triangle)
            }
            for f in [262, 330, 392, 523] as [Double] { s.tone(f, 1.15, 1.5, .triangle, gain: 0.12) }
        },
        "lifeline": { s, _ in for (i, f) in ([784, 988, 1175] as [Double]).enumerated() { s.tone(f, Double(i) * 0.07, 0.25, gain: 0.2) } },
        "family_over": { s, _ in s.tone(988, 0, 0.12, .square, gain: 0.08); s.tone(988, 0.2, 0.25, .square, gain: 0.08) },
        "walked": { s, _ in for (i, f) in ([784, 659, 784, 1047] as [Double]).enumerated() { s.tone(f, Double(i) * 0.14, 0.3, .triangle, gain: 0.2) } },
        "over": { s, _ in for (i, f) in ([392, 330, 262] as [Double]).enumerated() { s.tone(f, Double(i) * 0.2, 0.4, .triangle, gain: 0.18) } },
    ]
}
