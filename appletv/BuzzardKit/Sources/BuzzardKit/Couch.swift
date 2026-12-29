import Foundation

// Playing on an iPad or iPhone instead of a TV, with nobody hosting: the game's screens, tapped by
// the players, and a bar under them with what comes next. Buzzing in stays on the hub's buttons.
// These are the rules for it; the hub checks every action again.

/// Something tapped on the game's screen itself.
public enum ScreenTap: Equatable, Sendable {
    case pick(Int, Int)             // category, clue
    case seat(String)               // a player's picture on the title screen
    case answer(String)             // quiz ladder: "A"…"D"
    case lifeline(String)           // by its letter in the menu: "A", "B", "C"
    case walkAway

    /// What to ask the hub for, or nil when the tap means nothing right now.
    public func action(_ g: GameState) -> HubAction? {
        switch self {
        case let .pick(c, q):
            guard HostScreen(g).canPick, g.categories.indices.contains(c), g.categories[c].clues.indices.contains(q),
                  !g.categories[c].clues[q].used else { return nil }
            return .select(c, q)
        case let .seat(id):
            guard !g.started, let p = g.player(id), !p.hosting else { return nil }
            return .join(id, !p.joined)
        case let .answer(letter):
            guard let l = LadderControls(g), l.answers.contains(where: { $0.id == letter && $0.enabled && !$0.selected }) else { return nil }
            return .answer(letter)
        case let .lifeline(letter):
            guard let l = LadderControls(g), let i = ["A", "B", "C"].firstIndex(of: letter), l.lifelines[i].enabled else { return nil }
            return .lifeline(l.lifelines[i].id)
        case .walkAway:
            return LadderControls(g)?.canWalk == true ? .walkAway : nil
        }
    }
}

/// What the bar under the game offers now.
public enum CouchStep: Equatable, Sendable {
    case title
    case pick(Player?)
    /// A clue is up. `byItself`: buzzing opens when it has been read aloud.
    case reading(byItself: Bool)
    case buzz
    /// Someone says their answer out loud, then the answer is checked.
    case answering(Player?)
    case check(Player?)
    /// Nobody buzzed in; the answer is still hidden.
    case timeUp
    case answered
    /// `player` is nil when nobody has picked yet: then it's one of `players`.
    case dailyDouble(player: Player?, players: [Player])
    /// `waiting`: who still has to say what they risk (nobody with nothing to risk).
    case finalWagers(players: [Player], waiting: [Player])
    case finalClue
    case finalCheck(answer: String, waiting: [Player])
    // The quiz ladder
    case choose
    /// The hub's host button brought up the lifeline menu.
    case menu
    case confirm(String)
    case next(String)
    case wait
    /// A round of a multi-round game is over, and there's another.
    case roundOver(MatchState)
    case done

    /// `checking`: the players asked to see the answer (see `Couch.moment`).
    public init(_ g: GameState, checking: Bool) {
        if !g.started { self = .title; return }
        switch g.phase {
        case .board, .unknown: self = .pick(g.player(g.picker))
        case .reading: self = .reading(byItself: g.opensAt != nil)
        case .open: self = .buzz
        case .answering:
            let p = g.player(g.winner)
            self = checking ? .check(p) : .answering(p)
        case .reveal: self = g.answerShown ? .answered : .timeUp
        case .ddWager: self = .dailyDouble(player: g.player(g.picker), players: g.players.filter(\.playing))
        case .finalWager:
            let f = g.final, all = g.players.filter { f?.finalists.contains($0.id) == true }
            self = .finalWagers(players: all, waiting: all.filter { $0.score > 0 && f?.wagers[$0.id] == nil })
        case .finalClue:
            guard checking, let f = g.final else { self = .finalClue; return }
            self = .finalCheck(answer: f.response, waiting: g.players.filter { f.finalists.contains($0.id) && f.results[$0.id] == nil })
        case .question, .locked: self = .wait
        case .choosing where g.ladder?.menu == true: self = .menu
        case .choosing: self = g.ladder?.selected.map(CouchStep.confirm) ?? .choose
        case .result: self = .next(LadderControls(g)?.nextTitle ?? "Next")
        case .done: self = g.match.flatMap { $0.last ? nil : .roundOver($0) } ?? .done
        }
    }
}

public enum Couch {
    /// The moment an answer can be checked in: this player on this clue, or the final clue. When it
    /// changes, whatever was showing the answer hides it again. Nil: there's nothing to check.
    public static func moment(_ g: GameState) -> String? {
        switch g.phase {
        case .answering where g.ladder == nil:
            return ([g.id, g.winner ?? ""] + (g.current ?? []).map(String.init)).joined(separator: ",")
        case .finalClue: return g.id + ",final"
        default: return nil
        }
    }

    /// After "Missed it" everyone has seen the answer, so nobody else gets a try at the clue.
    public static let missed: [HubAction] = [.wrong, .reveal]
}

extension TVFrame {
    /// The same screen with the clue's answer on it, for players who are checking it themselves.
    public func showingAnswer(_ g: GameState) -> TVFrame {
        guard case let .clue(category, value, dd, text, open, deadline, answering, _) = screen, let c = g.clue else { return self }
        var f = self
        f.screen = .clue(category: category, value: value, dailyDouble: dd, text: text, buzzersOpen: open, deadline: deadline,
                         answering: answering, response: c.response)
        return f
    }
}

/// What a player may risk, with amounts to tap instead of typing.
public struct Wager: Equatable, Sendable {
    public let range: ClosedRange<Int>

    public static func dailyDouble(_ p: Player) -> Wager { Wager(range: 5...max(5, p.maxWager)) }
    public static func final(_ p: Player) -> Wager { Wager(range: 0...max(0, p.score)) }

    /// About half, in hundreds.
    public var start: Int { clamp(range.upperBound / 200 * 100) }
    public var half: Int { clamp(range.upperBound / 2) }

    /// One tap on − or +: to the next whole hundred, within what's allowed.
    public func step(_ n: Int, up: Bool) -> Int {
        clamp(up ? (n / 100 + 1) * 100 : (n - 1) / 100 * 100)
    }

    private func clamp(_ n: Int) -> Int { min(max(n, range.lowerBound), range.upperBound) }
}
