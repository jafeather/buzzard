import Foundation

/// What the TV shows for a given hub state: one case per screen, carrying only what that screen
/// may display. The rules mirror the web TV page (static/tv.html). In particular, a response is
/// only ever in a case once the hub has revealed it, so a view can't show it too early.
public enum Screen: Equatable, Sendable {
    /// Before the host starts: who has joined (an empty list means everyone will play).
    case title(game: String, joined: [Player], everyone: [Player])
    case board(categories: [Category], picker: Player?)
    /// A clue on screen. `buzzersOpen` while players can buzz, `answering` once someone has.
    /// On a Daily Double, `value` is the wager.
    case clue(category: String, value: Int, dailyDouble: Bool, text: String, buzzersOpen: Bool, deadline: Date?,
              answering: Player?, response: String?)
    case dailyDouble(category: String, player: Player?)
    case finalCategory(category: String)
    /// `deadline`: when the time to write the answer down ends, while it's running.
    case finalClue(category: String, text: String, timer: Final.Timer, seconds: Int, deadline: Date?)
    case done(standings: [Player], winners: [Player], finalResponse: String?)
    /// The quiz ladder: before the start (who's in the hot seat), a question, and the end.
    case ladderTitle(game: String, levels: Int, seat: Player?, everyone: [Player])
    case ladder(LadderQuestion)
    case ladderDone(LadderResult)

    public static func from(_ s: HubState) -> Screen {
        let g = s.game
        if let l = g.ladder {
            if !g.started {
                return .ladderTitle(game: g.title, levels: l.levels, seat: g.players.first(where: \.joined), everyone: g.players)
            }
            return g.phase == .done ? .ladderDone(LadderResult(l, g)) : .ladder(LadderQuestion(l, g))
        }
        if !g.started {
            let playing = g.players.filter { $0.joined }
            return .title(game: g.title, joined: playing, everyone: g.players)
        }
        let category: String = {
            guard let cur = g.current, cur.count == 2, g.categories.indices.contains(cur[0]) else { return "" }
            return g.categories[cur[0]].name
        }()
        switch g.phase {
        case .reading, .open, .answering, .reveal:
            guard let c = g.clue else { return .board(categories: g.categories, picker: g.player(g.picker)) }
            let base = c.value ?? cellValue(g)
            return .clue(category: category, value: c.dailyDouble ? (g.wager ?? base) : base,
                         dailyDouble: c.dailyDouble, text: c.clue,
                         buzzersOpen: g.phase == .open,
                         deadline: g.phase == .open ? g.deadline.map { Date(timeIntervalSince1970: $0) } : nil,
                         answering: g.phase == .answering ? g.player(g.winner ?? (c.dailyDouble ? g.picker : nil)) : nil,
                         response: g.phase == .reveal && g.answerShown ? c.response : nil)
        case .ddWager:
            return .dailyDouble(category: category, player: g.player(g.picker))
        case .finalWager:
            return .finalCategory(category: g.final?.category ?? "")
        case .finalClue:
            let timer = g.final?.timer ?? .off
            return .finalClue(category: g.final?.category ?? "", text: g.final?.clue ?? "", timer: timer, seconds: g.final?.timerS ?? 0,
                              deadline: timer == .running ? g.deadline.map { Date(timeIntervalSince1970: $0) } : nil)
        case .done:
            // Everyone who played, even if they were wrong on the last clue (excluded); in a
            // multi-round game also this round's host and whoever played before.
            let playing = g.players.filter { $0.playing || $0.standing }
            let standings = playing.sorted { $0.score > $1.score }
            return .done(standings: standings, winners: playing.filter { g.leaders.contains($0.id) },
                         finalResponse: g.final?.response)
        case .board, .unknown, .question, .choosing, .locked, .result:
            return .board(categories: g.categories, picker: g.player(g.picker))
        }
    }

    private static func cellValue(_ g: GameState) -> Int {
        guard let cur = g.current, cur.count == 2, g.categories.indices.contains(cur[0]),
              g.categories[cur[0]].clues.indices.contains(cur[1]) else { return 0 }
        return g.categories[cur[0]].clues[cur[1]].value
    }

    /// The text a view may show as "the answer", if any. Used by tests to prove nothing leaks.
    public var visibleResponse: String? {
        switch self {
        case .clue(_, _, _, _, _, _, _, let r): return r
        case .done(_, _, let r): return r
        case .ladder(let q): return q.answers.first { $0.look == .right }?.text
        default: return nil
        }
    }
}
