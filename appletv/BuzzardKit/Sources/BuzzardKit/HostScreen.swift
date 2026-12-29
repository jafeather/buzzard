import Foundation

// What the host's screen offers at each moment: the same rules as static/host.html and
// static/ladder-host.js, kept apart from the drawing so they can be tested. The hub checks every
// action again, so these only decide what's worth showing.

/// The game controls of a board game, and what's written above them.
public struct HostScreen: Equatable, Sendable {
    /// A clue (or the final, or a quiz ladder question) the host can look up.
    public struct Checkable: Equatable, Sendable {
        public var question: String
        public var answer: String
        public var refs: References?
    }

    public var phase: String                // "answering", "Question 3 of 10 · for $300"
    public var message: String
    public var clue: String?
    public var answer: String?
    /// A game is on: no choosing another one, but it can be ended.
    public var playing: Bool
    public var canStart: Bool
    /// The clue buttons are shown at all: not on the title, in the final round, or in a quiz ladder.
    public var showsClueButtons: Bool
    public var canOpen: Bool
    public var canJudge: Bool
    public var canReveal: Bool
    public var revealTitle: String
    public var canGoBack: Bool
    /// "Fix this result…" for the clue on screen.
    public var canFix: Bool
    public var canPick: Bool                // the board's cells work
    public var check: Checkable?
    /// Replay and Stop are worth showing: something on screen can be read aloud.
    public var canReplay: Bool

    public init(_ g: GameState) {
        let l = g.ladder
        let inFinal = g.phase == .finalWager || g.phase == .finalClue
        playing = g.started && g.phase != .done
        canStart = !g.started
        if let l {
            phase = !g.started ? "Quiz ladder" : g.phase == .done ? "Climb over"
                : "Question \(l.level) of \(l.levels) · for \(Money.format(l.prize))"
        } else {
            phase = g.match.flatMap { g.phase == .done ? $0.overText : nil } ?? Self.names[g.phase] ?? "Board"
        }
        if !g.headline.isEmpty { message = g.headline }
        else if l != nil, let p = g.players.first(where: \.joined) { message = "\(p.name) is in the hot seat" }
        else if l != nil { message = "Who's in the hot seat?" }
        else if !g.started { message = g.title }
        else if let p = g.player(g.picker) { message = "\(p.name) picks" }
        else { message = "Pick a clue" }

        clue = nil; answer = nil; check = nil
        if let l {
            if g.started, !l.question.isEmpty { clue = l.question }
        } else if let c = g.clue {
            clue = (g.wager.map { "Daily Double \(Money.format($0))" } ?? Money.format(c.value ?? 0)) + ": \(c.clue)"
            answer = c.response
            check = Checkable(question: c.clue, answer: c.response, refs: c.refs)
        } else if let f = g.final, inFinal || g.phase == .done {
            clue = "Final (\(f.category)): \(f.clue)"
            answer = f.response
            if g.phase == .finalClue { check = Checkable(question: f.clue, answer: f.response, refs: f.refs) }
        }

        showsClueButtons = l == nil && playing && !inFinal
        canOpen = l == nil && g.phase == .reading
        canJudge = g.phase == .answering
        canReveal = [.reading, .open, .answering, .ddWager].contains(g.phase) || (g.phase == .reveal && !g.answerShown)
        revealTitle = g.phase == .reveal ? "Show answer on TV" : "Reveal answer"
        canGoBack = g.phase == .reveal
        canFix = l == nil && g.phase == .reveal && g.current != nil
        canPick = l == nil && g.started && g.phase == .board
        canReplay = [.reading, .answering, .finalWager, .finalClue, .question, .choosing].contains(g.phase)
    }

    private static let names: [Phase: String] = [
        .board: "Board", .reading: "Reading", .open: "Buzzing open", .answering: "Answering", .reveal: "Answer",
        .ddWager: "Daily Double", .finalWager: "Final wagers", .finalClue: "Final clue", .done: "Game over",
    ]
}

/// The quiz ladder's controls.
public struct LadderControls: Equatable, Sendable {
    public struct Answer: Equatable, Sendable, Identifiable {
        public var id: String
        public var color: String
        public var text: String
        public var gone: Bool
        public var selected: Bool
        public var enabled: Bool
        public var right: Bool          // known only once the result is up
    }

    public struct Lifeline: Equatable, Sendable, Identifiable {
        public var id: String               // the hub's name for it
        public var title: String
        public var enabled: Bool
    }

    public var answers: [Answer]
    public var over: Bool                   // there's a result: only "next" is left
    public var nextTitle: String
    public var canLock: Bool
    public var lockTitle: String
    public var canWalk: Bool
    public var banked: Int
    public var lifelines: [Lifeline]
    public var canSkip: Bool
    /// The last answer was wrong or too late, and the host may count it as right after all.
    public var canAccept: Bool
    public var rightAnswer: String?         // "B, Honey". For the host's eyes, when they ask
    public var status: String
    public var check: HostScreen.Checkable?

    public init?(_ g: GameState) {
        guard let l = g.ladder else { return nil }
        let choosing = g.phase == .choosing
        let result = g.phase == .result
        over = result
        answers = g.phase == .done || !g.started ? [] : l.choices.map {
            Answer(id: $0.id, color: $0.color, text: $0.text, gone: $0.gone, selected: $0.id == l.selected,
                   enabled: choosing && !$0.gone, right: result && $0.id == l.correct)
        }
        nextTitle = l.outcome == "right" && l.won < l.levels ? "Next question" : "Finish"
        canLock = choosing && l.selected != nil
        lockTitle = l.selected.map { "Lock in \($0)" } ?? "Pick an answer, then lock it in"
        canWalk = choosing
        banked = l.banked
        lifelines = [
            Lifeline(id: "fifty_fifty", title: "50:50", enabled: choosing && l.lifelines["fifty_fifty"] == true),
            Lifeline(id: "ask_family", title: "Family", enabled: choosing && l.lifelines["ask_family"] == true),
            Lifeline(id: "swap", title: "New one", enabled: choosing && l.canSwap),
        ]
        canSkip = l.spare
        canAccept = (over || g.phase == .done) && (l.outcome == "wrong" || l.outcome == "timeout")
        let right = l.choices.first { $0.id == l.correct }
        rightAnswer = right.map { "\($0.id), \($0.text)" }
        check = right.map { .init(question: l.question, answer: $0.text, refs: l.refs) }
        status = "\(g.player(l.seat)?.name ?? "Nobody") is in the hot seat. "
            + "A wrong answer takes home \(Money.format(l.safeAmount))."
    }
}

/// Setting right who answered a clue, after the fact. Scores move by the difference (on the hub).
public struct ResultFix: Equatable, Sendable, Identifiable {
    public let category: Int
    public let clue: Int
    public let dailyDouble: Bool
    public private(set) var results: [String: Bool]
    public var wager: Int?
    public var id: String { "\(category),\(clue)" }

    /// Nil when there's no such clue.
    public init?(_ g: GameState, category: Int, clue: Int) {
        guard g.categories.indices.contains(category), g.categories[category].clues.indices.contains(clue) else { return nil }
        let o = g.categories[category].clues[clue].outcome
        self.category = category
        self.clue = clue
        results = o?.results ?? [:]
        dailyDouble = o?.dd ?? false
        wager = o?.dd == true ? o?.value : nil
    }

    /// nil: didn't answer. At most one player is right, and a Daily Double has only one player.
    public mutating func set(_ player: String, _ right: Bool?) {
        guard let right else { results[player] = nil; return }
        if dailyDouble { results = [:] }
        else if right { for (p, r) in results where r { results[p] = false } }
        results[player] = right
    }

    /// The clue is still fixable: played, or on screen with its answer up.
    public func stillValid(_ g: GameState) -> Bool {
        guard g.categories.indices.contains(category), g.categories[category].clues.indices.contains(clue) else { return false }
        return g.categories[category].clues[clue].used || (g.current == [category, clue] && g.phase == .reveal)
    }

    /// "Result: Emma +$200, Dad −$200"
    public func summary(_ g: GameState) -> String {
        let value = dailyDouble ? wager ?? 0 : g.categories[category].clues[clue].value
        let parts = g.players.compactMap { p in
            results[p.id].map { "\(p.name) \($0 ? "+" : "\u{2212}")\(Money.format(value))" }
        }
        return parts.isEmpty ? "Result: nobody answered (no points)." : "Result: " + parts.joined(separator: ", ")
    }

    public var action: HubAction {
        var f: [String: JSONValue] = ["category": .int(category), "clue": .int(clue),
                                      "results": .object(results.mapValues(JSONValue.bool))]
        if dailyDouble, let wager { f["amount"] = .int(wager) }
        return HubAction("rejudge", f)
    }

    /// What a played cell says: "✓ Emma", "✗ all", "nobody".
    public static func label(_ g: GameState, _ o: Cell.Outcome?) -> String {
        guard let o else { return "–" }
        if let right = o.results.first(where: \.value)?.key { return "✓ \(g.player(right)?.name ?? right)" }
        return o.results.isEmpty ? "nobody" : "✗ all"
    }
}

extension HostScreen.Checkable {
    /// Searches for a clue without sources (or for a second opinion).
    public var wikipedia: URL? { Self.search("https://en.wikipedia.org/w/index.php", "search", plainAnswer) }
    public var web: URL? { Self.search("https://duckduckgo.com/", "q", "\(question) \(plainAnswer)") }

    /// "What is Earth?" → "Earth"
    var plainAnswer: String {
        var s = answer.trimmingCharacters(in: .whitespaces)
        if let r = s.range(of: "^(what|who|where|when) (is|are|was|were) ", options: [.regularExpression, .caseInsensitive]) {
            s.removeSubrange(r)
        }
        return s.hasSuffix("?") ? String(s.dropLast()) : s
    }

    private static func search(_ base: String, _ key: String, _ text: String) -> URL? {
        var c = URLComponents(string: base)
        c?.queryItems = [URLQueryItem(name: key, value: text)]
        return c?.url
    }
}
