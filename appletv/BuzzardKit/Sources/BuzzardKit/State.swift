import Foundation

// The hub's state, as sent on ws://<hub>/ws (docs/tv-protocol.md). Fields no app needs are left
// out, and every field is optional or defaulted, so a newer hub never breaks an older app. What
// only the host app needs outside the game (the game list, birthdays, …) is in `HostState`.

public struct HubState: Decodable, Equatable, Sendable {
    public var game: GameState
    public var theme: Theme?
    public var network: Network?
    public var leaderboard: [LeaderRow]
    public var boot: String?
    public var sim: Bool?
    /// Read aloud: every reading of the game on the TV (`audio.urls`, only while reading aloud
    /// is on), to fetch ahead of time so a reading starts the moment its clue opens.
    public var audioURLs: [String]
    /// All of them are made, and the hub asks to hear when this screen has them: send this back
    /// (`HubConnection.gotAudio`).
    public var audioConfirm: String?
    /// The buzzer test, while it's on the TV: shown over the game.
    public var buzzTest: BuzzTest?

    enum CodingKeys: String, CodingKey { case game, theme, network, leaderboard, boot, sim, audio, buzzTest = "buzz_test" }
    private struct Audio: Decodable { var urls: [String: String]?; var confirm: String? }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        game = try c.decode(GameState.self, forKey: .game)
        theme = try? c.decode(Theme.self, forKey: .theme)
        network = try? c.decode(Network.self, forKey: .network)
        leaderboard = (try? c.decode([LeaderRow].self, forKey: .leaderboard)) ?? []
        boot = try? c.decode(String.self, forKey: .boot)
        sim = try? c.decode(Bool.self, forKey: .sim)
        let audio = try? c.decode(Audio.self, forKey: .audio)
        audioURLs = (audio?.urls ?? [:]).values.sorted()
        audioConfirm = audio?.confirm
        buzzTest = try? c.decode(BuzzTest.self, forKey: .buzzTest)
    }

    public static func decode(_ data: Data) throws -> HubState {
        try JSONDecoder().decode(HubState.self, from: data)
    }
}

public struct GameState: Decodable, Equatable, Sendable {
    public var id: String
    public var title: String
    public var started: Bool
    public var phase: Phase
    public var categories: [Category]
    public var current: [Int]?
    public var clue: Clue?
    public var answerShown: Bool
    public var players: [Player]
    public var picker: String?
    public var winner: String?
    public var wager: Int?
    public var deadline: Double?
    public var final: Final?
    public var leaders: [String]
    public var event: Event?
    public var message: String?
    public var settings: Settings
    public var ring: Ring?
    /// Read aloud: the reading the TV should be playing now, or nil.
    public var read: Reading?
    /// When buzzing opens by itself (phase `reading`). Not for the players to see: they wait for the light.
    public var opensAt: Double?
    /// The quiz ladder's part of the state, or nil in the board game.
    public var ladder: LadderState?
    /// The automatic catch-up handicap's settings; nil in a quiz ladder (no buzzing).
    public var catchUp: CatchUp?
    /// The multi-round game this board is a round of, or nil.
    public var match: MatchState?

    enum CodingKeys: String, CodingKey {
        case title, started, phase, categories, current, clue, players, picker, winner, wager, deadline
        case final, leaders, event, message, settings, ring, read, ladder, match
        case id = "game_id"
        case opensAt = "opens_at"
        case answerShown = "answer_shown"
        case catchUp = "catch_up"
    }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        id = (try? c.decode(String.self, forKey: .id)) ?? ""
        title = (try? c.decode(String.self, forKey: .title)) ?? ""
        started = (try? c.decode(Bool.self, forKey: .started)) ?? false
        phase = (try? c.decode(Phase.self, forKey: .phase)) ?? .board
        categories = (try? c.decode([Category].self, forKey: .categories)) ?? []
        current = try? c.decode([Int].self, forKey: .current)
        clue = try? c.decode(Clue.self, forKey: .clue)
        answerShown = (try? c.decode(Bool.self, forKey: .answerShown)) ?? false
        players = (try? c.decode([Player].self, forKey: .players)) ?? []
        picker = try? c.decode(String.self, forKey: .picker)
        winner = try? c.decode(String.self, forKey: .winner)
        wager = try? c.decode(Int.self, forKey: .wager)
        deadline = try? c.decode(Double.self, forKey: .deadline)
        final = try? c.decode(Final.self, forKey: .final)
        leaders = (try? c.decode([String].self, forKey: .leaders)) ?? []
        event = try? c.decode(Event.self, forKey: .event)
        message = try? c.decode(String.self, forKey: .message)
        settings = (try? c.decode(Settings.self, forKey: .settings)) ?? Settings()
        ring = try? c.decode(Ring.self, forKey: .ring)
        read = try? c.decode(Reading.self, forKey: .read)
        opensAt = try? c.decode(Double.self, forKey: .opensAt)
        ladder = try? c.decode(LadderState.self, forKey: .ladder)
        catchUp = try? c.decode(CatchUp.self, forKey: .catchUp)
        match = try? c.decode(MatchState.self, forKey: .match)
    }

    public func player(_ id: String?) -> Player? { players.first { $0.id == id } }

    /// `message`. Between two rounds without its "Round 1 is over.", which the screens say themselves.
    var headline: String {
        let m = message ?? ""
        guard phase == .done, match?.last == false,
              let r = m.range(of: #"^Round \d+ is over\. "#, options: .regularExpression) else { return m }
        return String(m[r.upperBound...])
    }
}

/// Game phases. Unknown phases (from a newer hub) decode as `.unknown` and show the board.
public enum Phase: String, Decodable, Sendable {
    case board, reading, open, answering, reveal
    case ddWager = "dd_wager", finalWager = "final_wager", finalClue = "final_clue", done
    case question, choosing, locked, result             // the quiz ladder
    case unknown

    public init(from d: Decoder) throws {
        self = Phase(rawValue: (try? d.singleValueContainer().decode(String.self)) ?? "") ?? .unknown
    }
}

public struct Category: Decodable, Equatable, Sendable {
    public var name: String
    public var clues: [Cell]
}

public struct Cell: Decodable, Equatable, Sendable {
    public var value: Int
    public var used: Bool
    /// Who answered it, for the host (nil until it's been played).
    public var outcome: Outcome?

    public struct Outcome: Decodable, Equatable, Sendable {
        public var results: [String: Bool]      // player id: right?
        public var value: Int                   // what it was worth: the wager on a Daily Double
        public var dd: Bool
    }

    enum CodingKeys: String, CodingKey { case value, used, outcome }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        value = try c.decode(Int.self, forKey: .value)
        used = (try? c.decode(Bool.self, forKey: .used)) ?? false
        outcome = try? c.decode(Outcome.self, forKey: .outcome)
    }
}

/// The automatic catch-up handicap: a short buzzer delay for a player far ahead.
public struct CatchUp: Decodable, Equatable, Sendable {
    public var on: Bool
    public var threshold: Int
    public var stepMs: Int
    public var capMs: Int

    enum CodingKeys: String, CodingKey { case on, threshold, stepMs = "step_ms", capMs = "cap_ms" }
}

/// Fact-check material for the host, on a clue or a question. Never shown on the TV.
public struct References: Decodable, Equatable, Sendable {
    public struct Source: Equatable, Sendable {
        public var title: String
        public var url: URL
    }

    public var sources: [Source]
    public var note: String?
    public var image: URL?

    public var isEmpty: Bool { sources.isEmpty && note == nil && image == nil }

    private struct Raw: Decodable { var url: String; var title: String? }
    enum CodingKeys: String, CodingKey { case sources, note, image }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        // A saved game may list plain addresses; the hub's state always has {url, title}.
        let raw = (try? c.decode([Raw].self, forKey: .sources))
            ?? (try? c.decode([String].self, forKey: .sources))?.map { Raw(url: $0) } ?? []
        sources = raw.compactMap { r in
            Self.web(r.url).map { Source(title: r.title.flatMap { $0.isEmpty ? nil : $0 } ?? Self.site($0), url: $0) }
        }
        note = try? c.decode(String.self, forKey: .note)
        image = (try? c.decode(String.self, forKey: .image)).flatMap(Self.web)
    }

    /// Games come from anywhere, so only web links are ever opened.
    static func web(_ s: String) -> URL? {
        guard let u = URL(string: s), u.scheme?.lowercased() == "http" || u.scheme?.lowercased() == "https",
              u.host != nil else { return nil }
        return u
    }

    public static func site(_ u: URL) -> String {
        let h = u.host ?? u.absoluteString
        return h.hasPrefix("www.") ? String(h.dropFirst(4)) : h
    }
}

public struct Clue: Decodable, Equatable, Sendable {
    public var clue: String
    public var response: String
    public var value: Int?
    public var dailyDouble: Bool
    public var image: String?
    public var refs: References?

    enum CodingKeys: String, CodingKey { case clue, response, value, image, dailyDouble = "daily_double" }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        clue = (try? c.decode(String.self, forKey: .clue)) ?? ""
        response = (try? c.decode(String.self, forKey: .response)) ?? ""
        value = try? c.decode(Int.self, forKey: .value)
        dailyDouble = (try? c.decode(Bool.self, forKey: .dailyDouble)) ?? false
        image = try? c.decode(String.self, forKey: .image)
        refs = try? References(from: d)
    }
}

public struct Player: Decodable, Equatable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var color: String
    public var score: Int
    public var joined: Bool
    public var playing: Bool
    public var excluded: Bool
    public var avatar: String?
    /// The automatic catch-up handicap: this player's buzzer delay right now (0: none, or an
    /// older hub).
    public var catchUpMs: Int
    /// The handicap the host set for this player.
    public var handicapMs: Int
    /// The most this player can wager on a Daily Double.
    public var maxWager: Int
    /// When they buzzed on this clue; nil when they didn't (or on an older hub).
    public var buzz: Buzz?
    /// Multi-round games: hosts this round, so isn't `playing`, but their score still counts.
    public var hosting: Bool
    /// Multi-round games: has a score in this game, playing this round or not.
    public var standing: Bool

    enum CodingKeys: String, CodingKey {
        case id, name, color, score, joined, playing, excluded, avatar, buzz, hosting, standing, catchUpMs = "catch_up_ms"
        case handicapMs = "handicap_ms", maxWager = "max_wager"
    }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = (try? c.decode(String.self, forKey: .name)) ?? id
        color = (try? c.decode(String.self, forKey: .color)) ?? "#888888"
        score = (try? c.decode(Int.self, forKey: .score)) ?? 0
        joined = (try? c.decode(Bool.self, forKey: .joined)) ?? false
        playing = (try? c.decode(Bool.self, forKey: .playing)) ?? true
        excluded = (try? c.decode(Bool.self, forKey: .excluded)) ?? false
        avatar = try? c.decode(String.self, forKey: .avatar)
        catchUpMs = (try? c.decode(Int.self, forKey: .catchUpMs)) ?? 0
        handicapMs = (try? c.decode(Int.self, forKey: .handicapMs)) ?? 0
        maxWager = (try? c.decode(Int.self, forKey: .maxWager)) ?? 0
        buzz = try? c.decode(Buzz.self, forKey: .buzz)
        hosting = (try? c.decode(Bool.self, forKey: .hosting)) ?? false
        standing = (try? c.decode(Bool.self, forKey: .standing)) ?? false
    }
}

public struct Final: Decodable, Equatable, Sendable {
    public var category: String
    public var clue: String
    public var response: String
    public var finalists: [String]
    public var wagers: [String: Int]
    public var results: [String: Bool]
    public var refs: References?
    /// The time to write the answer down.
    public var timer: Timer
    /// How long it is in all, in seconds.
    public var timerS: Int

    /// `ready`: the clue is being read out. `off`: no timer, also with a hub from before it had one.
    public enum Timer: String, Decodable, Sendable { case off, ready, running, up }

    enum CodingKeys: String, CodingKey { case category, clue, response, finalists, wagers, results, timer, timerS = "timer_s" }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        category = (try? c.decode(String.self, forKey: .category)) ?? ""
        clue = (try? c.decode(String.self, forKey: .clue)) ?? ""
        response = (try? c.decode(String.self, forKey: .response)) ?? ""
        finalists = (try? c.decode([String].self, forKey: .finalists)) ?? []
        wagers = (try? c.decode([String: Int].self, forKey: .wagers)) ?? [:]
        results = (try? c.decode([String: Bool].self, forKey: .results)) ?? [:]
        refs = try? References(from: d)
        timer = (try? c.decode(Timer.self, forKey: .timer)) ?? .off
        timerS = (try? c.decode(Int.self, forKey: .timerS)) ?? 0
    }
}

/// A clue (or the final category or clue) read aloud: an audio file on the hub. `seq` changes
/// for each new reading, including a Replay of the same clue.
public struct Reading: Decodable, Equatable, Sendable {
    public var key: String
    public var url: String          // "/tts/<key>.mp3"
    public var ms: Int
    public var seq: Int
    public var started: Double?
}

/// What just happened. `seq` increases, so each event plays its sound once.
public struct Event: Decodable, Equatable, Sendable {
    public var type: String
    public var player: String?
    public var seq: Int
}

public struct Settings: Decodable, Equatable, Sendable {
    public var soundOn: Bool = true
    public var volume: Int = 80
    public var buzzTimeoutS: Double = 5
    public var readAloud = false
    public var openAfterReading = false
    // For the host app's settings screen.
    public var questionTimerS: Int = 0
    /// Nil when the hub is older than the final round's timer.
    public var finalTimerS: Int?
    public var voiceSpeed = "normal"
    public var theme = "auto"
    public var hubName = ""
    public var cloudOn = true
    public var cloudCanHost = false
    public var statsOn = true
    public var gamesPerDay = 10
    /// Only paired phones can host (`HubAPI.phones`); nil when the hub is older than that.
    public var pairToHost: Bool?

    enum CodingKeys: String, CodingKey {
        case soundOn = "sound_on", volume, buzzTimeoutS = "buzz_timeout_s"
        case readAloud = "read_aloud", openAfterReading = "open_after_reading"
        case finalTimerS = "final_timer_s"
        case questionTimerS = "question_timer_s", voiceSpeed = "voice_speed", theme, hubName = "hub_name"
        case cloudOn = "cloud_on", cloudCanHost = "cloud_can_host", statsOn = "stats_on", gamesPerDay = "games_per_day"
        case pairToHost = "pair_to_host"
    }

    public init() {}

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        soundOn = (try? c.decode(Bool.self, forKey: .soundOn)) ?? true
        volume = (try? c.decode(Int.self, forKey: .volume)) ?? 80
        buzzTimeoutS = (try? c.decode(Double.self, forKey: .buzzTimeoutS)) ?? 5
        readAloud = (try? c.decode(Bool.self, forKey: .readAloud)) ?? false
        openAfterReading = (try? c.decode(Bool.self, forKey: .openAfterReading)) ?? false
        questionTimerS = (try? c.decode(Int.self, forKey: .questionTimerS)) ?? 0
        finalTimerS = try? c.decode(Int.self, forKey: .finalTimerS)
        voiceSpeed = (try? c.decode(String.self, forKey: .voiceSpeed)) ?? "normal"
        theme = (try? c.decode(String.self, forKey: .theme)) ?? "auto"
        hubName = (try? c.decode(String.self, forKey: .hubName)) ?? ""
        cloudOn = (try? c.decode(Bool.self, forKey: .cloudOn)) ?? true
        cloudCanHost = (try? c.decode(Bool.self, forKey: .cloudCanHost)) ?? false
        statsOn = (try? c.decode(Bool.self, forKey: .statsOn)) ?? true
        gamesPerDay = (try? c.decode(Int.self, forKey: .gamesPerDay)) ?? 10
        pairToHost = try? c.decode(Bool.self, forKey: .pairToHost)
    }
}

public struct Theme: Decodable, Equatable, Sendable {
    public var id: String
    public var label: String?
    public var assets: Assets?
    /// The line under the title screen's logo, and little pictures that drift over the screen.
    public var banner: String?
    public var bits: [String]?

    public struct Assets: Decodable, Equatable, Sendable {
        public var logo: String?
        public var mascot: String?
        public var stage: String?
    }
}

/// How phones reach the hub (diag.network() on the hub).
public struct Network: Decodable, Equatable, Sendable {
    public var host: String?            // "buzzard.local"
    public var ip: String?
    public var https: String?           // "https://s1.example.com", or nil
    public var hotspot: Hotspot?        // while the hub runs its own setup Wi-Fi

    public struct Hotspot: Decodable, Equatable, Sendable {
        public var ssid: String
        public var password: String?
    }

    enum CodingKeys: String, CodingKey { case host, ip, https, hotspot }

    public init(host: String? = nil, ip: String? = nil, https: String? = nil, hotspot: Hotspot? = nil) {
        self.host = host; self.ip = ip; self.https = https; self.hotspot = hotspot
    }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        host = try? c.decode(String.self, forKey: .host)
        ip = try? c.decode(String.self, forKey: .ip)
        https = try? c.decode(String.self, forKey: .https)
        hotspot = try? c.decode(Hotspot.self, forKey: .hotspot)
    }
}

/// The LED ring on the hub's lid: `mode` is off, dim, solid, pulse, …
public struct Ring: Decodable, Equatable, Sendable {
    public var mode: String
    public var color: String
}

/// One row of the all-time table on the game-over screen.
public struct LeaderRow: Decodable, Equatable, Sendable {
    public var name: String
    public var avatar: String?
    public var games: Int
    public var wins: Int
    public var best: Int
    /// How many of the games had the catch-up handicap on.
    public var catchUpGames: Int

    enum CodingKeys: String, CodingKey { case name, avatar, games, wins, best, catchUpGames = "catch_up_games" }

    public init(name: String, avatar: String? = nil, games: Int, wins: Int, best: Int, catchUpGames: Int = 0) {
        self.name = name; self.avatar = avatar; self.games = games; self.wins = wins; self.best = best; self.catchUpGames = catchUpGames
    }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        name = (try? c.decode(String.self, forKey: .name)) ?? ""
        avatar = try? c.decode(String.self, forKey: .avatar)
        games = (try? c.decode(Int.self, forKey: .games)) ?? 0
        wins = (try? c.decode(Int.self, forKey: .wins)) ?? 0
        best = (try? c.decode(Int.self, forKey: .best)) ?? 0
        catchUpGames = (try? c.decode(Int.self, forKey: .catchUpGames)) ?? 0
    }
}
