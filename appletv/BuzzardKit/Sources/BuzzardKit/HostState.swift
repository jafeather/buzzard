import Foundation

// What the host app needs from the hub on top of the game itself: the rest of the live state, and
// the answers of the REST API the web host, settings and /diag pages use (software/buzzard/server.py).
// Decoding is as forgiving as `HubState`: a missing or odd field never hides the rest.

/// The live state, as the host sees it.
public struct HostState: Decodable, Equatable, Sendable {
    public var hub: HubState
    public var games: [GameInfo]
    /// Games that were cut off and can be resumed, the latest first.
    public var unfinished: [UnfinishedGame]
    public var birthdays: [Birthday]
    public var audio: AudioState
    public var cloud: CloudStatus?
    public var wifiJob: WifiJob?
    public var maker: MakerState?       // nil: the hub is older than game making
    /// Only paired phones can host, and this isn't one: the rest is what a TV shows.
    public var needsPairing: Bool

    public var game: GameState { hub.game }

    enum CodingKeys: String, CodingKey { case games, unfinished, birthdays, audio, cloud, maker, host, wifiJob = "wifi_job" }

    public init(from d: Decoder) throws {
        hub = try HubState(from: d)
        let c = try d.container(keyedBy: CodingKeys.self)
        games = (try? c.decode([GameInfo].self, forKey: .games)) ?? []
        unfinished = (try? c.decode([UnfinishedGame].self, forKey: .unfinished)) ?? []
        birthdays = (try? c.decode([Birthday].self, forKey: .birthdays)) ?? []
        audio = (try? c.decode(AudioState.self, forKey: .audio)) ?? AudioState()
        cloud = try? c.decode(CloudStatus.self, forKey: .cloud)
        wifiJob = try? c.decode(WifiJob.self, forKey: .wifiJob)
        maker = try? c.decode(MakerState.self, forKey: .maker)
        needsPairing = (try? c.decode(Bool.self, forKey: .host)) == false
    }

    public static func decode(_ data: Data) throws -> HostState {
        try JSONDecoder().decode(HostState.self, from: data)
    }
}

/// A game that was cut off (the hub crashed, restarted or lost power, or another game was put on).
public struct UnfinishedGame: Decodable, Equatable, Sendable, Identifiable {
    public struct Player: Decodable, Equatable, Sendable, Identifiable {
        public var id: String
        public var name: String
        public var color: String
        public var score: Int
    }

    public var id: String               // this play of the game, not the game
    public var title: String
    public var at: Date                 // its last change
    public var played: Int
    public var clues: Int?              // nil: a quiz ladder
    public var players: [Player]

    enum CodingKeys: String, CodingKey { case title, at, played, clues, players, id = "play_id" }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        title = (try? c.decode(String.self, forKey: .title)) ?? "Game"
        at = Date(timeIntervalSince1970: (try? c.decode(Double.self, forKey: .at)) ?? 0)
        played = (try? c.decode(Int.self, forKey: .played)) ?? 0
        clues = try? c.decode(Int.self, forKey: .clues)
        players = (try? c.decode([Player].self, forKey: .players)) ?? []
    }

    /// "12 of 30 clues played", or "Question 7" in a quiz ladder.
    public var progress: String { clues.map { "\(played) of \($0) clues played" } ?? "Question \(played)" }
}

/// One game in the library.
public struct GameInfo: Decodable, Equatable, Sendable, Identifiable {
    public var id: String
    public var title: String
    public var gameType: String
    public var categories: [String]
    public var levels: Int?
    public var clues: Int
    public var audience: String
    public var difficulty: String
    public var madeBy: String
    public var builtin: Bool
    public var starred: Bool
    public var archived: Bool
    public var hasSources: Bool
    /// When it was last played to the end; nil = never.
    public var playedAt: Date?
    /// When the hub archives it by itself; nil = it doesn't (never played, starred, restored or archived).
    public var archivesAt: Date?
    /// A multi-round game's rounds; nil for any other game.
    public var rounds: [Round]?
    /// The round it goes on with, when it was left between two rounds.
    public var nextRound: Int?

    public struct Round: Decodable, Equatable, Sendable {
        public var gameID: String
        public var host: String             // a name, a button color, "none", or empty: the players take turns
        public var title: String?           // nil: its board is gone

        enum CodingKeys: String, CodingKey { case host, title, gameID = "game_id" }
    }

    enum CodingKeys: String, CodingKey {
        case id, title, categories, levels, clues, audience, difficulty, builtin, starred, archived, rounds
        case nextRound = "next_round"
        case gameType = "game_type", madeBy = "made_by", hasSources = "has_sources"
        case playedAt = "played_at", archivesAt = "archives_at"
    }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        title = (try? c.decode(String.self, forKey: .title)) ?? id
        gameType = (try? c.decode(String.self, forKey: .gameType)) ?? "jeopardy"
        categories = (try? c.decode([String].self, forKey: .categories)) ?? []
        levels = try? c.decode(Int.self, forKey: .levels)
        clues = (try? c.decode(Int.self, forKey: .clues)) ?? 0
        audience = (try? c.decode(String.self, forKey: .audience)) ?? ""
        difficulty = (try? c.decode(String.self, forKey: .difficulty)) ?? ""
        madeBy = (try? c.decode(String.self, forKey: .madeBy)) ?? ""
        builtin = (try? c.decode(Bool.self, forKey: .builtin)) ?? false
        starred = (try? c.decode(Bool.self, forKey: .starred)) ?? false
        archived = (try? c.decode(Bool.self, forKey: .archived)) ?? false
        hasSources = (try? c.decode(Bool.self, forKey: .hasSources)) ?? false
        playedAt = (try? c.decode(Double.self, forKey: .playedAt)).map(Date.init(timeIntervalSince1970:))
        archivesAt = (try? c.decode(Double.self, forKey: .archivesAt)).map(Date.init(timeIntervalSince1970:))
        rounds = try? c.decode([Round].self, forKey: .rounds)
        nextRound = try? c.decode(Int.self, forKey: .nextRound)
    }

    /// "ages 8 and up · mixed · Quiz ladder · 15 levels · 30 questions · built-in"
    public var summary: String {
        let size = rounds.map { "Multi-round game · \($0.count) rounds" + (nextRound.map { " · goes on with round \($0)" } ?? "") }
            ?? (gameType == "ladder" ? "Quiz ladder · \(levels ?? 15) levels · \(clues) questions"
            : "\(categories.count) categories · \(clues) clues")
        return [audience, difficulty, size, madeBy.isEmpty ? "" : "by \(madeBy)", builtin ? "built-in" : ""]
            .filter { !$0.isEmpty }.joined(separator: " · ")
    }
}

public struct Birthday: Decodable, Equatable, Sendable, Identifiable {
    public var name: String
    public var date: String             // "MM-DD"
    public var id: String { name }
    public var month: Int { Int(date.prefix(2)) ?? 1 }
    public var day: Int { Int(date.suffix(2)) ?? 1 }
}

/// Read aloud: the voice service, and how much of each game's audio is ready.
public struct AudioState: Decodable, Equatable, Sendable {
    /// One game's audio.
    public struct Progress: Decodable, Equatable, Sendable {
        public var ready: Int
        public var total: Int
        public var making: Bool
        public var cleared: Bool

        enum CodingKeys: String, CodingKey { case ready, total, making, cleared }

        public init(from d: Decoder) throws {
            let c = try d.container(keyedBy: CodingKeys.self)
            ready = (try? c.decode(Int.self, forKey: .ready)) ?? 0
            total = (try? c.decode(Int.self, forKey: .total)) ?? 0
            making = (try? c.decode(Bool.self, forKey: .making)) ?? false
            cleared = (try? c.decode(Bool.self, forKey: .cleared)) ?? false
        }

        /// "Audio ready", "Making audio… 12 of 31", "No audio yet".
        public var text: String {
            if cleared { return "Audio cleared: made again when you play this game" }
            if total == 0 { return "No audio yet" }
            if ready >= total { return "Audio ready" }
            if making { return "Making audio… \(ready) of \(total)" }
            return ready > 0 ? "Audio not ready \(ready)/\(total)" : "No audio yet"
        }

        /// For a tag in the game list; nil when there's nothing worth a tag.
        public var tag: String? {
            if cleared || total == 0 { return nil }
            if ready >= total { return "audio" }
            if making { return "making audio \(ready)/\(total)" }
            return ready > 0 ? "audio \(ready)/\(total)" : nil
        }
    }

    public var available = false
    public var up = false
    public var voice: String?
    public var voiceName: String?
    public var error: String?
    public var choice: String?
    public var switching = false
    public var percent: Int?
    public var voiceError: String?
    public var game: Progress?
    public var games: [String: Progress] = [:]

    enum CodingKeys: String, CodingKey {
        case available, up, voice, error, choice, switching, percent, game, games
        case voiceName = "voice_name", voiceError = "voice_error"
    }

    public init() {}

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        available = (try? c.decode(Bool.self, forKey: .available)) ?? false
        up = (try? c.decode(Bool.self, forKey: .up)) ?? false
        voice = try? c.decode(String.self, forKey: .voice)
        voiceName = try? c.decode(String.self, forKey: .voiceName)
        error = try? c.decode(String.self, forKey: .error)
        choice = try? c.decode(String.self, forKey: .choice)
        switching = (try? c.decode(Bool.self, forKey: .switching)) ?? false
        percent = try? c.decode(Int.self, forKey: .percent)
        voiceError = (try? c.decode(String.self, forKey: .voiceError)).flatMap { $0.isEmpty ? nil : $0 }
        game = try? c.decode(Progress.self, forKey: .game)
        games = (try? c.decode([String: Progress].self, forKey: .games)) ?? [:]
    }

    /// The line under the voice picker.
    public var voiceNote: String {
        if let voiceError { return "Couldn't switch: \(voiceError). Still using \(voiceName ?? "the old voice")." }
        if switching {
            if let percent { return "Downloading… \(percent)%." }
            return up ? "Switching…" : "Switches when the voice service is running."
        }
        return "Changing the voice re-makes all audio in the background; until a clue is ready, it plays silently."
    }
}

public struct CloudStatus: Decodable, Equatable, Sendable {
    public var configured: Bool
    public var connected: Bool
    public var error: String?
    public var mcpURL: String?
    public var relay: String?
    public var hubID: String?
    public var calls: Int

    enum CodingKeys: String, CodingKey { case configured, connected, error, relay, calls, mcpURL = "mcp_url", hubID = "hub_id" }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        configured = (try? c.decode(Bool.self, forKey: .configured)) ?? false
        connected = (try? c.decode(Bool.self, forKey: .connected)) ?? false
        error = try? c.decode(String.self, forKey: .error)
        mcpURL = try? c.decode(String.self, forKey: .mcpURL)
        relay = try? c.decode(String.self, forKey: .relay)
        hubID = try? c.decode(String.self, forKey: .hubID)
        calls = (try? c.decode(Int.self, forKey: .calls)) ?? 0
    }
}

/// `GET /api/cloud`: the assistants linked through the relay.
public struct CloudOverview: Decodable, Equatable, Sendable {
    public struct Link: Decodable, Equatable, Sendable, Identifiable {
        public var id: String
        public var name: String?
        public var client: String?
        public var lastUsed: Double?
        public var otherHubs: [String]?

        enum CodingKeys: String, CodingKey { case id, name, client, lastUsed = "last_used", otherHubs = "other_hubs" }
    }

    public var links: [Link]?
    public var error: String?
    public var queued: Int?
}

/// A one-time code for linking a cloud assistant. `expires` is in milliseconds.
public struct LinkCode: Decodable, Equatable, Sendable {
    public var code: String
    public var expires: Double
    public var expiresAt: Date { Date(timeIntervalSince1970: expires / 1000) }
}

/// An AI assistant paired on the home network.
public struct Agent: Decodable, Equatable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var lastUsed: Double?

    enum CodingKeys: String, CodingKey { case id, name, lastUsed = "last_used" }
}

/// The phones paired to host this hub; `you` is the id of the one that asked.
public struct PairedPhones: Decodable, Equatable, Sendable {
    public var on: Bool
    public var you: String?
    public var phones: [Agent]
}

public struct Voice: Decodable, Equatable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var mb: Int
    public var installed: Bool
    /// "Cori (British English, female) · 63 MB download"
    public var label: String { installed ? name : "\(name) · \(mb) MB download" }
}

/// A theme the host can pick.
public struct ThemeInfo: Decodable, Equatable, Sendable, Identifiable {
    public struct Window: Decodable, Equatable, Sendable { public var from: String; public var to: String }
    public var id: String
    public var label: String
    public var dates: [Window]
}

// MARK: Wi-Fi

/// A join in progress or just finished: `state` is connecting, connected or failed.
public struct WifiJob: Decodable, Equatable, Sendable {
    public var ssid: String
    public var state: String
    public var error: String?

    /// `hotspot`: the hub is running its own setup Wi-Fi.
    public func text(hotspot: Bool) -> String {
        switch state {
        case "connecting": return "Joining \(ssid)…"
        case "connected": return "Joined \(ssid)."
        default:
            var why = error ?? ""
            if let last = why.last, !".?!".contains(last) { why += "." }
            return "Couldn't join \(ssid): \(why) " + (hotspot ? "Still on the hotspot." : "Back on the previous network.")
        }
    }
}

public struct WifiOverview: Decodable, Equatable, Sendable {
    public struct Saved: Decodable, Equatable, Sendable, Identifiable {
        public var ssid: String
        public var active: Bool
        public var id: String { ssid }
    }

    public struct Nearby: Decodable, Equatable, Sendable, Identifiable {
        public var ssid: String
        public var signal: Int?
        public var secure: Bool
        public var id: String { ssid }
    }

    public var backend: String
    public var ssid: String?
    public var ethernet: String?
    public var hotspot: Bool
    public var saved: [Saved]
    public var job: WifiJob?
    public var nearby: [Nearby]?
    public var scanError: String?

    enum CodingKeys: String, CodingKey { case backend, ssid, ethernet, hotspot, saved, job, nearby, scanError = "scan_error" }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        backend = (try? c.decode(String.self, forKey: .backend)) ?? ""
        ssid = try? c.decode(String.self, forKey: .ssid)
        ethernet = try? c.decode(String.self, forKey: .ethernet)
        hotspot = (try? c.decode(Bool.self, forKey: .hotspot)) ?? false
        saved = (try? c.decode([Saved].self, forKey: .saved)) ?? []
        job = try? c.decode(WifiJob.self, forKey: .job)
        nearby = try? c.decode([Nearby].self, forKey: .nearby)
        scanError = try? c.decode(String.self, forKey: .scanError)
    }

    public var now: String {
        if hotspot { return "Hotspot BuzzardSetup is on" }
        if let ssid { return "On \(ssid)" }
        return ethernet != nil ? "On Ethernet" : "Not connected"
    }

    /// Forgetting the network the hub is on would cut it off, unless a cable keeps it reachable.
    public func canForget(_ n: Saved) -> Bool { !n.active || ethernet != nil }
}

// MARK: a saved game, for the preview

public struct SavedGame: Decodable, Equatable, Sendable {
    public struct Entry: Decodable, Equatable, Sendable {
        public var key = ""             // how the hub names it: c1q3, final, or q12 in a quiz ladder
        public var text: String         // the clue or the question
        public var answer: String
        public var wrong: [String]      // quiz ladder
        public var value: Int?
        public var level: Int?
        public var category: String?    // the final round
        public var dailyDouble: Bool
        public var say: String?         // how it's read aloud, when that differs
        public var refs: References?

        enum CodingKeys: String, CodingKey {
            case clue, response, question, correct, wrong, value, level, category, say, dailyDouble = "daily_double"
        }

        public init(from d: Decoder) throws {
            let c = try d.container(keyedBy: CodingKeys.self)
            text = (try? c.decode(String.self, forKey: .clue)) ?? (try? c.decode(String.self, forKey: .question)) ?? ""
            answer = (try? c.decode(String.self, forKey: .response)) ?? (try? c.decode(String.self, forKey: .correct)) ?? ""
            wrong = (try? c.decode([String].self, forKey: .wrong)) ?? []
            value = try? c.decode(Int.self, forKey: .value)
            level = try? c.decode(Int.self, forKey: .level)
            category = try? c.decode(String.self, forKey: .category)
            dailyDouble = (try? c.decode(Bool.self, forKey: .dailyDouble)) ?? false
            say = try? c.decode(String.self, forKey: .say)
            refs = try? References(from: d)
        }
    }

    public struct Section: Equatable, Sendable, Identifiable {
        public var id: Int
        public var title: String
        public var entries: [Entry]
    }

    public var title: String
    public var audience: String
    public var madeBy: String
    /// Categories, then the final round; or a quiz ladder's levels.
    public var sections: [Section]

    private struct RawCategory: Decodable { var name: String; var clues: [Entry] }
    enum CodingKeys: String, CodingKey { case title, audience, categories, final, questions, madeBy = "made_by" }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        title = (try? c.decode(String.self, forKey: .title)) ?? ""
        audience = (try? c.decode(String.self, forKey: .audience)) ?? ""
        madeBy = (try? c.decode(String.self, forKey: .madeBy)) ?? ""
        var parts: [(String, [Entry])] = ((try? c.decode([RawCategory].self, forKey: .categories)) ?? []).map { ($0.name, $0.clues) }
        if let f = try? c.decode(Entry.self, forKey: .final) { parts.append(("Final: \(f.category ?? "")", [f])) }
        for (n, part) in parts.enumerated() {
            for i in part.1.indices { parts[n].1[i].key = part.1[i].category == nil ? "c\(n + 1)q\(i + 1)" : "final" }
        }
        var questions = (try? c.decode([Entry].self, forKey: .questions)) ?? []
        for i in questions.indices { questions[i].key = "q\(i + 1)" }
        let byLevel = Dictionary(grouping: questions) { $0.level ?? 0 }
        parts += byLevel.sorted { $0.key < $1.key }.map { ("Level \($0.key)", $0.value) }
        sections = parts.enumerated().map { Section(id: $0.offset, title: $0.element.0, entries: $0.element.1) }
    }
}

/// The answer to saving a game or sending feedback.
public struct ImportResult: Decodable, Equatable, Sendable {
    public var gameID: String
    public var warnings: [String]?
    enum CodingKeys: String, CodingKey { case gameID = "game_id", warnings }
}

public struct FeedbackResult: Decodable, Equatable, Sendable {
    public var delivered: Bool?
    public var note: String?
    public var text: String { delivered == true ? "Sent. Thanks!" : note ?? "Saved on the hub." }
}
