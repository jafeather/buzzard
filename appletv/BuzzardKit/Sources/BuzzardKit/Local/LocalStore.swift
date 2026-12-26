import Foundation
import Observation

/// Everything this device keeps for playing without a hub: games copied from one (with their recorded
/// voice), player names and pictures, settings, results, and which questions have been shown.
///
///     state.json                  names, settings, results, seen questions
///     avatars/<file>
///     games/<id>/game.json        as the hub had it
///     games/<id>/voice.json       {"q0": {"file": "….mp3", "ms": 3100}, …}
///     games/<id>/<file>
@MainActor @Observable
public final class LocalStore {
    struct Result: Codable, Equatable {
        var at: Double, gameType: String, game: String, name: String, score: Int, won: Bool
    }

    struct Saved: Codable, Equatable {
        var names: [String: String] = [:]           // by color; missing: the color's own name
        var avatars: [String: String] = [:]         // player name: file
        var handicaps: [String: Int] = [:]          // player name: milliseconds their buzz counts later
        var results: [Result] = []
        var seen: [String: [String: Double]] = [:]  // game: question: when
        var readAloud = true
        var soundOn = true
        var volume = 80
        var questionTimerS = 0
        var finalTimerS = 30
        var theme = "auto"

        init() {}
        /// A field from a newer or older version never loses the rest.
        init(from d: Decoder) throws {
            let c = try d.container(keyedBy: CodingKeys.self)
            names = (try? c.decode([String: String].self, forKey: .names)) ?? [:]
            avatars = (try? c.decode([String: String].self, forKey: .avatars)) ?? [:]
            handicaps = (try? c.decode([String: Int].self, forKey: .handicaps)) ?? [:]
            results = (try? c.decode([Result].self, forKey: .results)) ?? []
            seen = (try? c.decode([String: [String: Double]].self, forKey: .seen)) ?? [:]
            readAloud = (try? c.decode(Bool.self, forKey: .readAloud)) ?? true
            soundOn = (try? c.decode(Bool.self, forKey: .soundOn)) ?? true
            volume = (try? c.decode(Int.self, forKey: .volume)) ?? 80
            questionTimerS = (try? c.decode(Int.self, forKey: .questionTimerS)) ?? 0
            finalTimerS = (try? c.decode(Int.self, forKey: .finalTimerS)) ?? 30
            theme = (try? c.decode(String.self, forKey: .theme)) ?? "auto"
        }
    }

    struct Recording: Codable, Equatable { var file: String; var ms: Int }

    /// A game that can be played here.
    public struct Game: Identifiable, Equatable {
        public let id: String
        public let title: String
        public let audience: String
        /// "ladder" or "jeopardy" (a board of clues).
        public let type: String
        /// "15 questions to the top", "6 categories and a final round".
        public let about: String
        /// Copied from a hub; false: it came with the app.
        public let kept: Bool
        /// How many of the hub's recordings came with it. 0: this device's own voice reads it.
        public let recordings: Int
    }

    private let root: URL
    private let builtin: URL?
    private let boards: Bool
    public let themes: LocalThemes
    /// What can be played here: copies from a hub first.
    public private(set) var games: [Game] = []
    var saved: Saved { didSet { if saved != oldValue { save() } } }

    /// `root`: this app's own folder for it. `builtin`, `themes`: folders in the app, from the hub's.
    /// `boards`: board games too; their buzz pads need an iPad's screen.
    public init(root: URL, builtin: URL?, themes: URL?, boards: Bool = true) {
        self.root = root
        self.boards = boards
        self.builtin = builtin
        self.themes = LocalThemes(folder: themes)
        saved = (try? JSONDecoder().decode(Saved.self, from: Data(contentsOf: root.appendingPathComponent("state.json")))) ?? Saved()
        games = list()
    }

    private func save() {
        try? FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        if let d = try? JSONEncoder().encode(saved) { try? d.write(to: root.appendingPathComponent("state.json"), options: .atomic) }
    }

    // MARK: settings

    /// Questions and answers are read aloud.
    public var readAloud: Bool { get { saved.readAloud } set { saved.readAloud = newValue } }
    /// Seconds to answer; 0: no limit.
    public var questionTimerS: Int { get { saved.questionTimerS } set { saved.questionTimerS = min(120, max(0, newValue)) } }
    /// Seconds to write the final answer down; 0: no timer.
    public var finalTimerS: Int { get { saved.finalTimerS } set { saved.finalTimerS = min(300, max(0, newValue)) } }
    /// "auto" (by date) or a theme's id.
    public var themeChoice: String { get { saved.theme } set { saved.theme = newValue } }
    public var theme: Theme? {
        try? JSONDecoder().decode(Theme.self, from: JSONSerialization.data(withJSONObject: themes.state(saved.theme)))
    }

    // MARK: players

    public func name(_ player: String) -> String { saved.names[player] ?? LocalPlayer.colorNames[player] ?? player }

    public func setName(_ player: String, _ name: String) {
        let tidy = String(name.split(whereSeparator: \.isWhitespace).joined(separator: " ").prefix(20))
        saved.names[player] = tidy.isEmpty || tidy == LocalPlayer.colorNames[player] ? nil : tidy
    }

    public func avatar(_ name: String) -> URL? {
        saved.avatars[name].map { root.appendingPathComponent("avatars/\($0)") }
    }

    /// How much later than others this player's buzz counts, in milliseconds.
    public func handicap(_ name: String) -> Int { saved.handicaps[name] ?? 0 }
    public func setHandicap(_ name: String, _ ms: Int) { saved.handicaps[name] = ms > 0 ? min(500, ms) : nil }

    // MARK: games

    private func folder(_ id: String) -> URL { root.appendingPathComponent("games/\(id)", isDirectory: true) }

    /// The hub's own rule for ids, so one is always safe as a folder name.
    static func valid(_ id: String) -> Bool { id.range(of: "^[a-z0-9][a-z0-9-]{0,63}$", options: .regularExpression) != nil }

    private func list() -> [Game] {
        let list = { (u: URL) in ((try? FileManager.default.contentsOfDirectory(atPath: u.path)) ?? []).filter { !$0.hasPrefix(".") } }
        let kept = Set(list(root.appendingPathComponent("games")).filter(Self.valid))
        let own = Set(builtin.map(list)?.filter { $0.hasSuffix(".json") }.map { String($0.dropLast(5)) } ?? [])
        return kept.union(own).compactMap { id -> Game? in
            guard let data = data(id) else { return nil }
            let title: String, type: String, about: String
            if let g = LadderRules(data, id: id) {
                (title, type, about) = (g.title, "ladder", "\(g.levels) questions to the top")
            } else if boards, let g = BoardRules(data, id: id) {
                let n = g.categories.count
                (title, type, about) = (g.title, "jeopardy", "\(n) categor\(n == 1 ? "y" : "ies")\(g.final == nil ? "" : " and a final round")")
            } else { return nil }
            return Game(id: id, title: title, audience: data["audience"] as? String ?? "", type: type, about: about,
                        kept: kept.contains(id), recordings: recordings(id).count)
        }
        .sorted { ($0.kept ? 0 : 1, $0.title.lowercased()) < ($1.kept ? 0 : 1, $1.title.lowercased()) }
    }

    /// The game's file: the copy from a hub if there is one, else the app's own.
    func data(_ id: String) -> [String: Any]? {
        guard Self.valid(id) else { return nil }
        let places = [folder(id).appendingPathComponent("game.json"), builtin?.appendingPathComponent("\(id).json")]
        for case let u? in places {
            if let d = try? Data(contentsOf: u), let g = try? JSONSerialization.jsonObject(with: d) as? [String: Any] { return g }
        }
        return nil
    }

    private func recordings(_ id: String) -> [String: Recording] {
        (try? JSONDecoder().decode([String: Recording].self, from: Data(contentsOf: folder(id).appendingPathComponent("voice.json")))) ?? [:]
    }

    /// The hub's recordings of a game: by the hub's name for each, the file and its length.
    func voice(_ id: String) -> [String: (url: URL, ms: Int)] {
        recordings(id).mapValues { (folder(id).appendingPathComponent($0.file), $0.ms) }
    }

    /// The copy of a hub's game, if there is one.
    public func kept(_ id: String) -> Game? { games.first { $0.id == id && $0.kept } }

    /// Whether the copy here is what the hub has now.
    public func matches(_ copy: Data, _ id: String) -> Bool {
        guard let a = data(id), let b = try? JSONSerialization.jsonObject(with: copy) as? [String: Any] else { return false }
        return NSDictionary(dictionary: a) == NSDictionary(dictionary: b)
    }

    /// Whether a hub's game can be played here.
    public func playable(_ info: GameInfo) -> Bool { info.gameType == "ladder" || boards && info.gameType == "jeopardy" }

    /// Saves a copy. It's put together on the side first, so an older copy survives if this fails.
    public func keep(_ c: GameCopy) throws {
        guard Self.valid(c.id), let d = try? JSONSerialization.jsonObject(with: c.game) as? [String: Any], LadderRules(d, id: c.id) != nil || boards && BoardRules(d, id: c.id) != nil else {
            throw HubError.refused("This app can't play that game without a hub yet.")
        }
        let fm = FileManager.default, new = root.appendingPathComponent("games/.new-\(c.id)", isDirectory: true)
        try? fm.removeItem(at: new)
        try fm.createDirectory(at: new, withIntermediateDirectories: true)
        do {
            try c.game.write(to: new.appendingPathComponent("game.json"))
            var voice: [String: Recording] = [:]
            for (name, r) in c.readings {
                let file = "\(name).\(r.type)"
                try r.data.write(to: new.appendingPathComponent(file))
                voice[name] = Recording(file: file, ms: r.ms)
            }
            try JSONEncoder().encode(voice).write(to: new.appendingPathComponent("voice.json"))
            try? fm.removeItem(at: folder(c.id))
            try fm.moveItem(at: new, to: folder(c.id))
        } catch {
            try? fm.removeItem(at: new)
            throw HubError.refused("Couldn't save it: \(error.localizedDescription)")
        }
        keep(c.players)
        games = list()
    }

    /// The hub's players, for the colors that have no name here yet, and everyone's picture.
    private func keep(_ players: [GameCopy.Person]) {
        let folder = root.appendingPathComponent("avatars", isDirectory: true)
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        for p in players where p.name != LocalPlayer.colorNames[p.id] {
            if p.handicapMs > 0, saved.handicaps[p.name] == nil { saved.handicaps[p.name] = p.handicapMs }
            if saved.names[p.id] == nil, !saved.names.values.contains(p.name) { setName(p.id, p.name) }
            if let a = p.picture, (try? a.data.write(to: folder.appendingPathComponent(a.file))) != nil { saved.avatars[p.name] = a.file }
        }
    }

    public func remove(_ id: String) {
        guard Self.valid(id) else { return }
        try? FileManager.default.removeItem(at: folder(id))
        games = list()
    }

    // MARK: results

    /// The all-time table on this device, in history.py's order: a quiz ladder's best climb first, a board game's most wins.
    public func leaderboard(_ type: String) -> [LeaderRow] {
        Dictionary(grouping: saved.results.filter { $0.gameType == type }) { $0.name.lowercased() }.values.map { r in
            LeaderRow(name: r.last!.name, avatar: avatar(r.last!.name)?.absoluteString, games: r.count,
                      wins: r.filter(\.won).count, best: r.map(\.score).max() ?? 0)
        }
        .sorted {
            type == "ladder" ? ($0.best, $0.wins, $1.name) > ($1.best, $1.wins, $0.name) : ($0.wins, $0.best, $1.name) > ($1.wins, $1.best, $0.name)
        }
    }

    /// One game's results. Only players with a name count. The same `at` and game again replaces them (a fixed result).
    func record(_ all: [Result]) {
        guard let first = all.first else { return }
        saved.results.removeAll { $0.at == first.at && $0.game == first.game }
        saved.results += all.filter { !LocalPlayer.colorNames.values.contains($0.name) }
    }
}

/// A game as it was on the hub, with everything needed to play it without one.
public struct GameCopy: Sendable {
    public struct Reading: Sendable { public var type: String; public var ms: Int; public var data: Data }
    public struct Picture: Sendable { public var file: String; public var data: Data }
    public struct Person: Sendable { public var id: String; public var name: String; public var handicapMs = 0; public var picture: Picture? }
    public var id: String
    public var game: Data
    public var readings: [String: Reading]
    public var players: [Person]
}

extension HubAPI {
    /// A game's file as the hub has it.
    public func gameFile(_ id: String) async throws -> Data { try await send("GET", ["api", "games", id]) }

    /// Fetches a game, its recorded voice, and the players. `progress` is 0 to 1.
    public func copy(_ id: String, players: [Player], progress: @escaping @Sendable (Double) -> Void = { _ in }) async throws -> GameCopy {
        struct Files: Decodable { struct File: Decodable { var url: String; var ms: Int }; var readings: [String: File] }
        let game = try await gameFile(id)
        var files: [String: Files.File] = [:]
        do {
            let f: Files = try await get(["api", "games", id, "readings"], timeout: 30)
            files = f.readings
        } catch HubError.refused {}                 // an older hub: the device's own voice reads this game
        var readings: [String: GameCopy.Reading] = [:]
        try await withThrowingTaskGroup(of: (String, GameCopy.Reading?).self) { group in
            var waiting = files.filter { $0.key.range(of: "^[a-z0-9_-]+$", options: .regularExpression) != nil }.makeIterator()
            func next() -> Bool {
                guard let (name, f) = waiting.next() else { return false }
                group.addTask {
                    let type = f.url.hasSuffix(".wav") ? "wav" : "mp3"
                    return (name, try await file(f.url).map { GameCopy.Reading(type: type, ms: f.ms, data: $0) })
                }
                return true
            }
            for _ in 0..<6 where !next() { break }
            var done = 0
            while let (name, r) = try await group.next() {
                readings[name] = r
                done += 1
                progress(Double(done) / Double(files.count))
                _ = next()
            }
        }
        var people: [GameCopy.Person] = []
        for p in players {
            var picture: GameCopy.Picture?
            if let path = p.avatar?.split(separator: "?").first.map(String.init), let d = try? await file(path) {
                let name = path.split(separator: "/").last.map(String.init) ?? ""
                if name.range(of: "^[a-z0-9]+\\.[a-z]+$", options: .regularExpression) != nil { picture = .init(file: name, data: d) }
            }
            people.append(.init(id: p.id, name: p.name, handicapMs: p.handicapMs, picture: picture))
        }
        return GameCopy(id: id, game: game, readings: readings, players: people)
    }

    /// A file by its path on the hub; nil if it isn't there (any more).
    private func file(_ path: String) async throws -> Data? {
        do { return try await send("GET", path.split(separator: "/").map(String.init), timeout: 30) }
        catch HubError.refused { return nil }
    }
}
