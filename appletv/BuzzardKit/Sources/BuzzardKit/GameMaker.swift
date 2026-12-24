import Foundation

// Making a new game with the owner's AI account (a ChatGPT plan, or a Claude or OpenAI key): what /make does on the web (docs/make-a-game.md).
// The hub does the work and one job at a time; every screen sees how far it is in the live state.

/// `maker` in the live state. It never holds a question, an answer or a name.
public struct MakerState: Decodable, Equatable, Sendable {
    /// choose: the host looks at the categories. The three after it mean the hub is working.
    public enum Phase: String, Sendable { case idle, choose, lineup, writing, replacing, done, error }

    public struct Category: Decodable, Equatable, Sendable {
        public var name: String
        public var about: String
        public init(name: String, about: String = "") { self.name = name; self.about = about }
    }

    public var phase: Phase
    public var step: String             // "Writing the questions…"
    public var connected: Bool          // an AI account is connected
    public var ai: String               // its name: "ChatGPT", "Claude" or "OpenAI"; empty when none is
    public var leftToday: Int
    public var error: String?
    public var categories: [Category]
    public var spares: [Category]
    public var gameID: String?
    public var title: String?

    public var working: Bool { phase == .lineup || phase == .writing || phase == .replacing }

    enum CodingKeys: String, CodingKey {
        case phase, step, connected, ai, error, categories, spares, title, leftToday = "left_today", gameID = "game_id"
    }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        phase = (try? c.decode(String.self, forKey: .phase)).flatMap(Phase.init) ?? .idle
        step = (try? c.decode(String.self, forKey: .step)) ?? ""
        connected = (try? c.decode(Bool.self, forKey: .connected)) ?? false
        ai = (try? c.decode(String.self, forKey: .ai)) ?? ""
        leftToday = (try? c.decode(Int.self, forKey: .leftToday)) ?? 0
        error = try? c.decode(String.self, forKey: .error)
        categories = (try? c.decode([Category].self, forKey: .categories)) ?? []
        spares = (try? c.decode([Category].self, forKey: .spares)) ?? []
        gameID = try? c.decode(String.self, forKey: .gameID)
        title = try? c.decode(String.self, forKey: .title)
    }
}

/// Roughly how old a player is: a number, or "adult".
public enum PlayerAge: Decodable, Hashable, Sendable {
    case years(Int), adult

    public init(from d: Decoder) throws {
        let c = try d.singleValueContainer()
        if let n = try? c.decode(Int.self) { self = .years(n) } else { _ = try c.decode(String.self); self = .adult }
    }

    /// What a picker offers. A saved age outside it is shown as the nearest one.
    public static let choices: [PlayerAge] = (3...17).map { .years($0) } + [.adult]
    public var choice: PlayerAge {
        guard case .years(let n) = self else { return .adult }
        return n > 17 ? .adult : .years(max(3, n))
    }

    public var text: String { if case .years(let n) = self { return "\(n)" } else { return "Adult" } }
    var json: JSONValue { if case .years(let n) = self { return .int(n) } else { return "adult" } }
}

/// `GET /api/make`: what the form starts with.
public struct MakeForm: Decodable, Equatable, Sendable {
    public var seats: [String]              // named players on the buzzers now
    public var players: [String]            // and everyone the hub knows
    public var ages: [String: PlayerAge]
}

/// The form for a new game.
public struct GameBrief: Equatable, Sendable {
    public enum Kind: String, CaseIterable, Sendable { case full, quick, ladder }

    public struct Player: Equatable, Sendable, Identifiable {
        public var name: String
        public var age: PlayerAge?
        public var plays: Bool
        public var id: String { name }
    }

    public var kind = Kind.full
    public var players: [Player] = []
    public var topics = ""
    public var difficulty = "mixed"
    public var final = true
    public var notes = ""

    public init() {}

    /// Fills in who's there, keeping anyone already on the form.
    public mutating func fill(_ f: MakeForm) {
        for name in f.players where !players.contains(where: { $0.name == name }) {
            players.append(Player(name: name, age: f.ages[name]?.choice, plays: f.seats.contains(name)))
        }
    }

    public mutating func add(_ name: String) {
        let n = String(name.trimmingCharacters(in: .whitespacesAndNewlines).prefix(20))
        guard !n.isEmpty, !players.contains(where: { $0.name == n }) else { return }
        players.append(Player(name: n, age: nil, plays: true))
    }

    public var topicList: [String] {
        topics.components(separatedBy: CharacterSet(charactersIn: ",;\n")).map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
    }

    /// Someone who plays but has no age yet.
    public var missingAge: String? { players.first { $0.plays && $0.age == nil }?.name }

    /// What's sent: ages, never names.
    var body: JSONValue {
        .object(["game_type": kind == .ladder ? "ladder" : "jeopardy", "size": kind == .quick ? "quick" : "standard",
                 "ages": .array(players.filter(\.plays).compactMap { $0.age?.json }),
                 "topics": .array(topicList.map { .string($0) }), "difficulty": .string(difficulty),
                 "final": .bool(final), "notes": .string(notes)])
    }
}

/// `GET /api/ai`: the connected account. The hub keeps the key or sign-in and never sends it.
public struct AIAccount: Decodable, Equatable, Sendable {
    public var connected: Bool
    public var provider: String             // "chatgpt", "claude" or "openai"
    public var name: String
    public var account: String              // "j…@example.com", "key ending in Wxyz"
    public var usageURL: String
    public var confirmed: Bool?             // after disconnecting: the provider said so, too
    enum CodingKeys: String, CodingKey { case connected, provider, name, account, confirmed, usageURL = "usage_url" }
}

public struct GameModels: Decodable, Equatable, Sendable {
    public struct Model: Decodable, Equatable, Sendable, Identifiable { public var id: String; public var name: String }
    public var models: [Model]
    public var chosen: String               // empty: automatic
}

/// ChatGPT sends the browser back to this address on the device itself, which a web page can't
/// hear but an app can (RFC 8252). The hub fixes the address: `REDIRECT` in chatgpt.py.
public enum SignInReply {
    public static let port: UInt16 = 1455

    /// The whole address, from the first line of the browser's request; nil for anything else.
    public static func address(from request: Data) -> String? {
        let line = String(decoding: request.prefix(8192), as: UTF8.self).prefix { $0 != "\r\n" && $0 != "\n" }.split(separator: " ")
        guard line.count == 3, line[0] == "GET", line[1].hasPrefix("/auth/callback?") else { return nil }
        return "http://127.0.0.1:\(port)\(line[1])"
    }
}

extension HubAPI {
    public func makeForm() async throws -> MakeForm { try await get(["api", "make"]) }

    /// A question that narrows down a topic too broad for good clues, or nil when it's fine.
    public func narrow(_ topic: String) async throws -> String? {
        struct R: Decodable { struct N: Decodable { var ask: String }; var narrow: N? }
        let r: R = try await get(["api", "make", "topic"], query: ["topic": topic])
        return r.narrow?.ask
    }

    /// Starts a game: the hub proposes categories, or writes a quiz ladder straight away.
    public func startMaking(_ b: GameBrief) async throws { _ = try await send("POST", ["api", "make", "lineup"], body: b.body) }
    public func write(_ categories: [String]) async throws {
        _ = try await send("POST", ["api", "make", "write"], body: .object(["categories": .array(categories.map { .string($0) })]))
    }
    /// `question` is a `SavedGame.Entry.key`.
    public func replace(_ question: String, in game: String) async throws {
        _ = try await send("POST", ["api", "make", "replace"],
                           body: .object(["game_id": .string(game), "question": .string(question)]))
    }
    /// Stops the job, or clears a finished one. A saved game stays.
    public func cancelMaking() async throws { _ = try await send("POST", ["api", "make", "cancel"]) }

    public func ages() async throws -> [String: PlayerAge] {
        struct R: Decodable { var ages: [String: PlayerAge] }
        let r: R = try await get(["api", "ages"])
        return r.ages
    }

    public func aiAccount() async throws -> AIAccount { try await get(["api", "ai"]) }
    public func gameModels() async throws -> GameModels { try await get(["api", "ai", "models"], timeout: 30) }
    public func startSignIn() async throws -> URL {
        struct R: Decodable { var url: URL }
        let r: R = try decode(await send("POST", ["api", "chatgpt", "start"]))
        return r.url
    }
    public func finishSignIn(_ address: String) async throws {
        _ = try await send("POST", ["api", "chatgpt", "finish"], body: .object(["address": .string(address)]), timeout: 45)
    }
    /// Connects a Claude or OpenAI API key in place of whatever was connected. The hub checks it first.
    public func useKey(_ key: String) async throws {
        _ = try await send("POST", ["api", "ai", "key"], body: .object(["key": .string(key)]), timeout: 45)
    }
    public func disconnectAI() async throws -> AIAccount { try decode(await send("DELETE", ["api", "ai"], timeout: 30)) }
}

extension HubAction {
    /// nil forgets the age.
    public static func age(_ name: String, _ age: PlayerAge?) -> HubAction {
        .init("age", ["name": .string(name), "age": age?.json ?? ""])
    }
}
