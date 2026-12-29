import Foundation

/// Everything around the screen, as on the web TV: the header (game title and the gold
/// message), the scores strip and the ring. A view draws `screen` in the middle.
public struct TVFrame: Equatable, Sendable {
    public var screen: Screen
    public var title: String
    /// The gold banner ("Emma picks", "Buzz in!"). Empty when there's nothing to say.
    public var message: String
    /// The scores strip: empty before the start and at game over (that screen has a podium).
    public var scores: [Score]
    public var ring: Ring?
    /// Whether to show "BUZZ NOW!", once buzzing has opened by itself.
    public var buzzNow: Bool
    /// How long the buzz window lasts (settings.buzz_timeout_s), for the countdown bar.
    public var buzzWindow: Double
    /// The hub's theme: its art (`theme.assets`) and, by id, the colors (`palette`).
    public var theme: Theme?
    public var palette: Palette
    /// Changes when the hub app restarts (an update): reload the theme art.
    public var boot: String?
    /// For the title screen's addresses (`Addresses(network:base:)`).
    public var network: Network?
    /// The all-time table for the game-over screen (top 5).
    public var leaderboard: [LeaderRow]
    /// Which screen this is, for transitions: a new key cross-fades, the same key updates in
    /// place (a score change, who buzzed, the answer). Mirrors the key in tv.html's renderOverlay.
    public var key: String
    /// The multi-round game this is a round of: its name, the round and who hosts it.
    public var match: MatchState?
    /// The buzzer test takes the whole TV; the game waits behind it.
    public var buzzTest: BuzzTest?
    /// For the test's countdown beeps: perceptual, as EventPlayer's; 0 when sound is off.
    public var volume: Float

    public struct Score: Equatable, Sendable, Identifiable {
        public var player: Player
        /// Answered wrong on this clue, so can't buzz again: drawn dimmed.
        public var out: Bool
        /// Answering right now: raised.
        public var hot: Bool
        public var id: String { player.id }
    }

    public static func from(_ s: HubState) -> TVFrame {
        let g = s.game
        let showScores = g.started && g.phase != .done && g.ladder == nil
        let scores = showScores ? g.players.filter { $0.playing || $0.hosting }.map {
            Score(player: $0, out: $0.excluded, hot: g.phase == .answering && g.winner == $0.id)
        } : []
        let current = g.current.map { $0.map(String.init).joined(separator: ",") } ?? ""
        let key: String = {
            if s.buzzTest != nil { return "buzztest" }
            if !g.started { return "title" + (g.match.map { String($0.round) } ?? "") }
            if let l = g.ladder { return g.phase == .done ? "done" : "ladder\(l.asked)" }
            switch g.phase {
            case .done: return "done"
            case .finalWager: return "final_wager"
            case .finalClue: return "final_clue"
            case .ddWager: return "dd" + current
            case .reading, .open, .answering, .reveal: return g.clue == nil ? "board" : "clue" + current
            case .board, .unknown, .question, .choosing, .locked, .result: return "board"
            }
        }()
        let volume = Float(max(0, min(100, g.settings.volume))) / 100
        let between = g.phase == .done && g.match?.last == false        // the all-time table waits for the end
        return TVFrame(screen: Screen.from(s), title: g.title + (g.match.map { " · \($0.roundText)" } ?? ""), message: g.headline, scores: scores,
                       ring: g.ring,
                       buzzNow: g.phase == .open && (g.settings.openAfterReading || g.settings.readAloud),
                       buzzWindow: g.settings.buzzTimeoutS, theme: s.theme,
                       palette: .forTheme(s.theme?.id, banner: s.theme?.banner), boot: s.boot, network: s.network,
                       leaderboard: between ? [] : Array(s.leaderboard.prefix(5)), key: key,
                       match: g.match,
                       buzzTest: s.buzzTest, volume: g.settings.soundOn ? volume * volume : 0)
    }
}
