import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

/// A value in a request to the hub.
public enum JSONValue: Encodable, Equatable, Sendable, ExpressibleByStringLiteral, ExpressibleByBooleanLiteral, ExpressibleByIntegerLiteral {
    case string(String), int(Int), double(Double), bool(Bool)
    case array([JSONValue]), object([String: JSONValue])

    public init(stringLiteral v: String) { self = .string(v) }
    public init(booleanLiteral v: Bool) { self = .bool(v) }
    public init(integerLiteral v: Int) { self = .int(v) }

    public func encode(to e: Encoder) throws {
        var c = e.singleValueContainer()
        switch self {
        case .string(let v): try c.encode(v)
        case .int(let v): try c.encode(v)
        case .double(let v): try c.encode(v)
        case .bool(let v): try c.encode(v)
        case .array(let v): try c.encode(v)
        case .object(let v): try c.encode(v)
        }
    }
}

/// Something the host does: `POST /api/action`. The names and fields are the hub's
/// (`Hub.do()` in software/buzzard/hub.py); the hub decides whether each is allowed right now.
public struct HubAction: Equatable, Sendable {
    public var name: String
    public var fields: [String: JSONValue]

    public init(_ name: String, _ fields: [String: JSONValue] = [:]) { self.name = name; self.fields = fields }

    var body: JSONValue { .object(fields.merging(["action": .string(name)]) { $1 }) }

    // Running a board game
    public static let start = HubAction("start"), end = HubAction("end"), open = HubAction("open")
    public static let correct = HubAction("correct"), wrong = HubAction("wrong")
    public static let reveal = HubAction("reveal"), board = HubAction("board")
    public static let readReplay = HubAction("read_replay"), readStop = HubAction("read_stop")
    public static let finalClue = HubAction("final_clue"), finalTimer = HubAction("final_timer")
    public static func load(_ game: String) -> HubAction { .init("load", ["game_id": .string(game)]) }
    /// `play` is an `UnfinishedGame`'s id.
    public static func resume(_ play: String) -> HubAction { .init("resume", ["play_id": .string(play)]) }
    public static func forgetUnfinished(_ play: String) -> HubAction { .init("forget_unfinished", ["play_id": .string(play)]) }
    public static func select(_ category: Int, _ clue: Int) -> HubAction {
        .init("select", ["category": .int(category), "clue": .int(clue)])
    }
    public static func dailyDouble(_ player: String, _ amount: Int) -> HubAction {
        .init("dd_wager", ["player": .string(player), "amount": .int(amount)])
    }
    public static func finalWager(_ player: String, _ amount: Int) -> HubAction {
        .init("final_wager", ["player": .string(player), "amount": .int(amount)])
    }
    public static func finalJudge(_ player: String, _ correct: Bool) -> HubAction {
        .init("final_judge", ["player": .string(player), "correct": .bool(correct)])
    }
    public static func finalRejudge(_ player: String, _ correct: Bool) -> HubAction {
        .init("final_rejudge", ["player": .string(player), "correct": .bool(correct)])
    }

    // Multi-round games (Match.swift)
    public static let nextRound = HubAction("next_round"), startOver = HubAction("start_over")
    /// Someone else hosts this round; nil: somebody without a buzzer.
    public static func roundHost(_ player: String?) -> HubAction { .init("round_host", ["player": .string(player ?? "none")]) }

    // Players
    public static func join(_ player: String, _ on: Bool) -> HubAction { .init(on ? "join" : "leave", ["player": .string(player)]) }
    public static func name(_ player: String, _ name: String) -> HubAction {
        .init("name", ["player": .string(player), "name": .string(name)])
    }
    public static func adjust(_ player: String, _ delta: Int) -> HubAction {
        .init("adjust", ["player": .string(player), "delta": .int(delta)])
    }
    public static func handicap(_ player: String, _ ms: Int) -> HubAction {
        .init("handicap", ["player": .string(player), "ms": .int(ms)])
    }

    // The quiz ladder
    public static let lock = HubAction("lock"), next = HubAction("next"), walkAway = HubAction("walk_away")
    public static let skip = HubAction("skip"), acceptAnswer = HubAction("accept_answer")
    public static func answer(_ choice: String) -> HubAction { .init("answer", ["choice": .string(choice)]) }
    public static func lifeline(_ which: String) -> HubAction { .init("lifeline", ["lifeline": .string(which)]) }

    // Settings and upkeep
    public static func settings(_ field: String, _ value: JSONValue) -> HubAction { .init("settings", [field: value]) }
    public static func catchUp(_ field: String, _ value: JSONValue) -> HubAction { .init("catch_up", [field: value]) }
    /// `date` is "MM-DD"; empty forgets the birthday.
    public static func birthday(_ name: String, _ date: String) -> HubAction {
        .init("birthday", ["name": .string(name), "date": .string(date)])
    }
    public static func clearAudio(_ game: String) -> HubAction { .init("clear_audio", ["game_id": .string(game)]) }
    public static let clearAllAudio = HubAction("clear_all_audio")
}

/// Why the hub said no, in words for the host.
public enum HubError: LocalizedError, Equatable, Sendable {
    case refused(String)
    /// Saving a game whose clues contain their own answers; the host may save it anyway.
    case giveaways([String])
    case unreachable(String)

    public var errorDescription: String? {
        switch self {
        case .refused(let why): return why
        case .giveaways(let list): return "These clues give their answer away:\n" + list.joined(separator: "\n")
        case .unreachable(let why): return "Couldn't reach the hub. \(why)"
        }
    }

    static func from(status: Int, _ data: Data) -> HubError {
        struct Text: Decodable { var detail: String }
        struct Giveaways: Decodable { struct D: Decodable { var giveaways: [String] }; var detail: D }
        let dec = JSONDecoder()
        if let g = try? dec.decode(Giveaways.self, from: data) { return .giveaways(g.detail.giveaways) }
        if let t = try? dec.decode(Text.self, from: data) { return .refused(t.detail) }
        return .refused("The hub answered with an error (\(status)).")
    }
}

/// The hub's REST API: what the web host, settings and /diag pages call.
public struct HubAPI: Sendable {
    public let base: URL
    /// This device's key, once it's paired (`pair`).
    let key: String?
    private let session: URLSession

    public init(base: URL, key: String? = nil, session: URLSession = .shared) {
        self.base = base; self.key = key; self.session = session
    }

    /// Whether a hub answers here, for choosing between its addresses.
    public func answers(within seconds: TimeInterval = 4) async -> Bool {
        (try? await send("GET", ["api", "state"], timeout: seconds)) != nil
    }

    // MARK: actions and games

    public func act(_ a: HubAction) async throws { _ = try await send("POST", ["api", "action"], body: a.body) }

    public func games(archived: Bool = false) async throws -> [GameInfo] {
        try await get(["api", "games"], query: ["archived": archived ? "true" : "false"])
    }
    public func game(_ id: String) async throws -> SavedGame { try await get(["api", "games", id]) }
    /// Problems in a saved game (clues that give their answer away, repeats).
    public func check(_ id: String) async throws -> [String] {
        struct R: Decodable { var warnings: [String]? }
        let r: R = try await get(["api", "games", id, "check"])
        return r.warnings ?? []
    }
    public func star(_ id: String, _ on: Bool) async throws {
        _ = try await send("POST", ["api", "games", id, "star"], body: .object(["starred": .bool(on)]))
    }
    public func archive(_ id: String, _ on: Bool) async throws {
        _ = try await send("POST", ["api", "games", id, "archive"], body: .object(["archived": .bool(on)]))
    }

    /// Saves a game pasted as JSON; `load` also puts it on the TV.
    public func importGame(_ json: String, load: Bool, allowGiveaways: Bool = false) async throws -> ImportResult {
        guard let game = try? JSONSerialization.jsonObject(with: Data(json.utf8)) as? [String: Any] else {
            throw HubError.refused("That isn't valid JSON.")
        }
        let body = try JSONSerialization.data(withJSONObject: ["game": game, "load": load, "allow_giveaways": allowGiveaways])
        return try decode(await send("POST", ["api", "games"], data: body, type: "application/json"))
    }

    /// Saves a new multi-round game; `load` also puts it on the TV.
    public func save(_ match: MatchDraft, load: Bool) async throws {
        _ = try await send("POST", ["api", "games"], body: .object(["game": match.json, "load": .bool(load)]))
    }

    // MARK: player pictures

    public func setAvatar(_ player: String, jpeg: Data) async throws {
        let mark = "buzzard-\(UUID().uuidString)"
        var d = Data("--\(mark)\r\nContent-Disposition: form-data; name=\"player\"\r\n\r\n\(player)\r\n".utf8)
        d += Data(("--\(mark)\r\nContent-Disposition: form-data; name=\"file\"; filename=\"picture.jpg\"\r\n"
            + "Content-Type: image/jpeg\r\n\r\n").utf8)
        d += jpeg
        d += Data("\r\n--\(mark)--\r\n".utf8)
        _ = try await send("POST", ["api", "players", "avatar"], data: d, type: "multipart/form-data; boundary=\(mark)")
    }
    public func removeAvatar(_ player: String) async throws {
        _ = try await send("DELETE", ["api", "players", "avatar"], query: ["player": player])
    }

    // MARK: settings

    public func themes() async throws -> [ThemeInfo] {
        struct R: Decodable { var themes: [ThemeInfo] }
        let r: R = try await get(["api", "themes"])
        return r.themes
    }
    public func voices() async throws -> [Voice] {
        struct R: Decodable { var voices: [Voice] }
        let r: R = try await get(["api", "voices"])
        return r.voices
    }
    public func agents() async throws -> [Agent] { try await get(["api", "agents"]) }
    public func removeAgent(_ id: String) async throws { _ = try await send("DELETE", ["api", "agents", id]) }
    public func cloud() async throws -> CloudOverview { try await get(["api", "cloud"]) }
    public func linkCode() async throws -> LinkCode { try decode(await send("POST", ["api", "cloud", "link-code"])) }
    public func removeCloudLink(_ id: String) async throws { _ = try await send("DELETE", ["api", "cloud", "links", id]) }
    /// `scan` looks for networks nearby, which takes the hub some seconds.
    public func wifi(scan: Bool = false) async throws -> WifiOverview {
        try await get(["api", "wifi"], query: scan ? ["scan": "true"] : [:], timeout: scan ? 45 : 15)
    }
    public func addWifi(_ ssid: String, password: String, join: Bool) async throws {
        _ = try await send("POST", ["api", "wifi"],
                           body: .object(["ssid": .string(ssid), "password": .string(password), "connect": .bool(join)]))
    }
    public func forgetWifi(_ ssid: String) async throws { _ = try await send("DELETE", ["api", "wifi", ssid]) }
    public func feedback(kind: String, message: String, game: String?) async throws -> FeedbackResult {
        var b: [String: JSONValue] = ["kind": .string(kind), "message": .string(message)]
        if let game { b["game_id"] = .string(game) }
        return try decode(await send("POST", ["api", "feedback"], body: .object(b), timeout: 30))
    }

    // MARK: restart and shut down (software/buzzard/power.py)

    public enum Power: String, Sendable { case restart, shutdown }

    /// Returns what the hub says happens next. `duringGame`: go ahead although the game being played is lost.
    public func power(_ what: Power, duringGame: Bool) async throws -> String {
        struct R: Decodable { var message: String }
        let r: R = try decode(await send("POST", ["api", "power"],
                                         body: .object(["action": .string(what.rawValue), "during_game": .bool(duringGame)]), timeout: 30))
        return r.message
    }

    // MARK: who can host (software/buzzard/access.py)

    /// Pairs this device with the code on the TV: the key to use from now on.
    public func pair(code: String, name: String) async throws -> String {
        struct R: Decodable { var key: String }
        let r: R = try decode(await send("POST", ["api", "phones", "pair"],
                                         body: .object(["code": .string(code), "name": .string(name), "app": true])))
        return r.key
    }
    public func phones() async throws -> PairedPhones { try await get(["api", "phones"]) }
    public func removePhone(_ id: String) async throws { _ = try await send("DELETE", ["api", "phones", id]) }
    /// Lets only paired phones host, or everyone. Turning it on pairs this device: returns its new key.
    public func onlyPairedPhones(_ on: Bool, name: String) async throws -> String? {
        struct R: Decodable { var key: String? }
        let r: R = try decode(await send("POST", ["api", "phones", "only"],
                                         body: .object(["on": .bool(on), "name": .string(name), "app": true])))
        return r.key
    }
    /// The TV's code, to pair another phone. Only for a paired one.
    public func pairingCode() async throws -> String {
        struct R: Decodable { var pin: String }
        let r: R = try await get(["api", "pin"])
        return r.pin
    }

    // MARK: diagnostics

    /// Asked for over and over, so one that hangs is given up on soon.
    public func diagnostics() async throws -> Diagnostics { try await get(["api", "diag"], timeout: 5) }
    public func storage() async throws -> StorageUse { try await get(["api", "diag", "storage"], timeout: 30) }
    public func calibration() async throws -> RingCalibration { try await get(["api", "diag", "ring", "calibration"]) }
    public func calibrate(_ change: [String: JSONValue]) async throws -> RingCalibration {
        try decode(await send("POST", ["api", "diag", "ring", "calibration"], body: .object(change)))
    }
    /// Holds a color on the ring for 20 s while it's being tuned.
    public func showOnRing(_ color: String) async throws {
        _ = try await send("POST", ["api", "diag", "ring", "show"], body: .object(["color": .string(color), "seconds": 20]))
    }
    public func testRing(_ pattern: String) async throws {
        _ = try await send("POST", ["api", "diag", "ring"], body: .object(["pattern": .string(pattern), "seconds": 8]))
    }
    /// Simulator hubs only.
    public func press(_ button: String) async throws { _ = try await send("POST", ["api", "press", button]) }
    public func nameCard(_ id: String, _ name: String) async throws {
        _ = try await send("PUT", ["api", "cards", id], body: .object(["name": .string(name)]))
    }
    public func forgetCard(_ id: String) async throws { _ = try await send("DELETE", ["api", "cards", id]) }
    /// Simulator hubs only.
    public func tapCard(_ id: String) async throws { _ = try await send("POST", ["api", "cards", id, "tap"]) }

    // MARK: requests

    /// Path parts are escaped one by one, so a Wi-Fi name with a slash or a space stays one part.
    func url(_ path: [String], query: [String: String] = [:]) -> URL {
        var ok = CharacterSet.alphanumerics
        ok.insert(charactersIn: "-._~")
        let esc = { (s: String) in s.addingPercentEncoding(withAllowedCharacters: ok) ?? s }
        var c = URLComponents(url: base, resolvingAgainstBaseURL: false)!
        c.percentEncodedPath = "/" + path.map(esc).joined(separator: "/")
        if !query.isEmpty {
            c.percentEncodedQuery = query.sorted { $0.key < $1.key }.map { "\(esc($0.key))=\(esc($0.value))" }.joined(separator: "&")
        }
        return c.url!
    }

    func get<T: Decodable>(_ path: [String], query: [String: String] = [:], timeout: TimeInterval = 15) async throws -> T {
        try decode(await send("GET", path, query: query, timeout: timeout))
    }

    func decode<T: Decodable>(_ data: Data) throws -> T {
        do { return try JSONDecoder().decode(T.self, from: data) }
        catch { throw HubError.refused("The hub sent something this app doesn't understand. Update both to the newest version.") }
    }

    func send(_ method: String, _ path: [String], query: [String: String] = [:], body: JSONValue,
                      timeout: TimeInterval = 15) async throws -> Data {
        try await send(method, path, query: query, data: JSONEncoder().encode(body), type: "application/json", timeout: timeout)
    }

    func send(_ method: String, _ path: [String], query: [String: String] = [:], data: Data? = nil,
                      type: String? = nil, timeout: TimeInterval = 15) async throws -> Data {
        var r = URLRequest(url: url(path, query: query), cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: timeout)
        r.httpMethod = method
        r.httpBody = data
        if let key { r.setValue("Bearer \(key)", forHTTPHeaderField: "Authorization") }
        if let type { r.setValue(type, forHTTPHeaderField: "Content-Type") }
        let (out, resp): (Data, URLResponse)
        do { (out, resp) = try await session.data(for: r) }
        catch is CancellationError { throw CancellationError() }
        catch let e as URLError where e.code == .cancelled { throw CancellationError() }
        catch { throw HubError.unreachable(error.localizedDescription) }
        let status = (resp as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(status) else { throw HubError.from(status: status, out) }
        return out
    }
}
