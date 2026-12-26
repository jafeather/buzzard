import Foundation

/// Reads any text aloud, for games without the hub's recordings: makes sound files ahead of time.
@MainActor
public protocol LocalVoice: AnyObject {
    /// The finished file for a text, or nil while there's none.
    func find(_ text: String) -> (url: URL, ms: Int)?
    /// The texts of the game that was just chosen, the first ones first.
    func make(_ texts: [String])
}

/// Plays a game on this device alone. It takes the same actions as a hub and answers with the same
/// state, so the app's screens don't know the difference. What hub.py does around the rules is here:
/// the timers, reading aloud, opening the buzz pads, names and results.
@MainActor
public final class LocalHub {
    public let store: LocalStore
    public weak var voice: LocalVoice?
    /// Every new state, also when a timer changed it.
    public var changed: ((HostState) -> Void)?
    public private(set) var state: HostState?

    /// One of the two is on.
    private var ladder: LadderRules?
    private var board: BoardRules?
    private let clock: () -> Double
    /// Nanoseconds since the device started, like a touch's timestamp.
    private let uptime: () -> Int
    private let dice: Dice
    private var recordings: [String: (url: URL, ms: Int)] = [:]
    private var timer: Task<Void, Never>?
    private var timerFor: Double?
    private var read: [String: Any]?
    private var readMoment: [Int]?
    private var readSeq = 0
    private var asked = 0
    private var saved: (at: Double, revision: Int)?
    private var opensAt: Double?
    private var openSeq = 0

    /// Seconds to buzz in (the hub's default).
    static let buzzS = 5.0

    public init(store: LocalStore, dice: Dice = RandomDice(), clock: @escaping () -> Double = { Date().timeIntervalSince1970 },
                uptime: @escaping () -> Int = { Int(ProcessInfo.processInfo.systemUptime * 1e9) }) {
        self.store = store; self.dice = dice; self.clock = clock; self.uptime = uptime
    }

    deinit { timer?.cancel() }

    /// Puts a game on its title screen. The same players usually go again, so they stay in.
    public func load(_ id: String) throws {
        let last = ladder.map { [$0.seat ?? $0.joined].compactMap { $0 } } ?? board.map { b in LocalPlayer.ids.filter(b.joined.contains) } ?? []
        if let data = store.data(id), let g = LadderRules(data, id: id, timerS: Double(store.saved.questionTimerS), seen: store.saved.seen[id] ?? [:],
                                                         dice: dice, clock: clock) {
            g.names = names
            if let p = last.first { g.join(p) }
            setPace(g)
            (ladder, board) = (g, nil)
        } else if let data = store.data(id), let g = BoardRules(data, id: id, names: names, finalTimerS: store.saved.finalTimerS, dice: dice, clock: clock) {
            for p in last { g.join(p) }
            (ladder, board) = (nil, g)
        } else {
            throw HubError.refused("That game isn't on this device any more.")
        }
        recordings = store.voice(id)
        (read, readMoment, asked, saved, opensAt, openSeq) = (nil, nil, 0, nil, nil, 0)
        makeVoice()
        update()
    }

    private func setPace(_ g: LadderRules) {
        g.pace = { [weak self, weak g] text, step in
            guard let self, let g, let name = g.recording(step), let r = self.reading(name, step == 0 ? g.spoken : text) else {
                return LadderRules.defaultPace(text, step)
            }
            return Double(r.ms) / 1000 + 0.35
        }
    }

    /// Leaves the game: nothing of it is kept, except which questions were shown.
    public func close() {
        timer?.cancel()
        (timer, timerFor, ladder, board, state, read, readMoment, opensAt) = (nil, nil, nil, nil, nil, nil, nil, nil)
    }

    private var names: [String: String] { Dictionary(uniqueKeysWithValues: LocalPlayer.ids.map { ($0, store.name($0)) }) }

    // MARK: actions

    public func act(_ a: HubAction) throws {
        if a.name == "load" { return try load(a.text("game_id") ?? "") }
        if a.name == "settings" { return change(a) }
        if let board { try act(a, board) } else if let ladder { try act(a, ladder) }
        else { throw HubError.refused("Choose a game first.") }
    }

    private func act(_ a: HubAction, _ g: LadderRules) throws {
        switch a.name {
        case "join", "leave":
            guard !g.started else { throw HubError.refused("Players join on the title screen, before the game starts.") }
            g.join(a.text("player") ?? "", a.name == "join")
        case "start": g.start()
        case "answer": try g.answer(a.text("choice") ?? "")
        case "lock": try g.lock()
        case "next": try g.next()
        case "lifeline": try g.lifeline(a.text("lifeline") ?? "")
        case "walk_away": try g.walkAway()
        case "skip": try g.skip()
        case "accept_answer": try g.acceptAnswer()
        case "end": return try load(g.id)
        case "read_replay": try replay(g.reading == nil ? nil : (g.recording(0)!, g.spoken))
        case "read_stop": read = nil
        default: throw HubError.refused("That needs a Buzzard hub.")
        }
        update()
    }

    private func act(_ a: HubAction, _ g: BoardRules) throws {
        let p = a.text("player") ?? ""
        switch a.name {
        case "join", "leave":
            guard !g.started else { throw HubError.refused("Players join on the title screen, before the game starts.") }
            g.join(p, a.name == "join")
        case "start":
            for p in LocalPlayer.ids { g.setHandicap(p, ms: store.handicap(store.name(p))) }
            g.start()
        case "select": g.select(a.number("category") ?? -1, a.number("clue") ?? -1)
        case "open": g.open()
        case "correct", "wrong": g.judge(a.name == "correct")
        case "reveal": g.reveal()
        case "board": g.board()
        case "dd_wager": try g.dailyDouble(p, a.number("amount") ?? 0)
        case "final_wager": try g.finalWager(p, a.number("amount") ?? 0)
        case "final_clue": g.finalClue()
        case "final_timer": try g.finalTimer()
        case "final_judge": try g.finalJudge(p, a.flag("correct") ?? false)
        case "end": return try load(g.id)
        case "read_replay":
            try replay(g.reading.map { ($0.name, $0.text) })
            if opensAt != nil { schedulePads(g) }           // they light up after this reading instead
        case "read_stop": read = nil
        default: throw HubError.refused("That needs a Buzzard hub.")
        }
        update()
    }

    /// A finger on a player's pad. `at`: the touch's own time (`uptime`), so a slow moment in the app is no unfair start.
    public func press(_ player: String, at: Int) {
        guard let g = board else { return }
        g.press(player, at)
        g.resolve(uptime())
        update()
    }

    private func replay(_ what: (name: String, text: String)?) throws {
        guard let what else { throw HubError.refused("There's nothing on screen to read.") }
        guard store.saved.readAloud else { throw HubError.refused("Reading aloud is off.") }
        guard start(reading: what.name, what.text) else { throw HubError.refused("There's no voice for this yet.") }
    }

    private func change(_ a: HubAction) {
        if case .bool(let on)? = a.fields["read_aloud"] {
            store.saved.readAloud = on
            if on { makeVoice() } else { read = nil }       // on: from the next thing to read
        }
        if case .bool(let on)? = a.fields["sound_on"] { store.saved.soundOn = on }
        if case .int(let v)? = a.fields["volume"] { store.saved.volume = min(100, max(0, v)) }
        if case .int(let v)? = a.fields["question_timer_s"] {
            store.saved.questionTimerS = min(120, max(0, v))
            ladder?.timerS = Double(store.saved.questionTimerS)
        }
        if case .int(let v)? = a.fields["final_timer_s"] {
            store.saved.finalTimerS = min(300, max(0, v))
            board?.finalTimerS = store.saved.finalTimerS
        }
        if case .string(let v)? = a.fields["theme"] { store.saved.theme = v }
        update()
    }

    // MARK: after every change

    /// Runs the game's next step if it's due. The timer calls it, and tests do with their own clock.
    func tick() {
        timerFor = nil
        ladder?.tick()
        if let board {
            if let at = opensAt, at <= clock() { opensAt = nil; board.hostButton() }
            if let at = board.decidedAt { if at <= uptime() { board.resolve(uptime()) } }
            else if board.phase == .finalClue { board.tick() }
            else if board.phase == .open, let end = board.deadline, end <= clock() { board.timeout() }
        }
        update()
    }

    /// When something happens by itself.
    private var due: Double? {
        guard let board else { return ladder?.nextDue }
        if let at = board.decidedAt { return clock() + max(0, Double(at - uptime()) / 1e9) }
        return board.phase == .open ? board.deadline : board.nextDue ?? opensAt
    }

    private func update() {
        guard ladder != nil || board != nil else { return }
        updateReading()
        if let board {
            if board.phase != .reading, !board.finalTimerReady { opensAt = nil }
            if board.phase == .open, openSeq != board.openSeq {
                openSeq = board.openSeq
                board.deadline = clock() + Self.buzzS
            }
        }
        if let due {
            if timerFor != due {
                timer?.cancel()
                timerFor = due
                let wait = max(0, due - clock())
                timer = Task { [weak self] in
                    try? await Task.sleep(nanoseconds: UInt64(wait * 1e9))
                    if !Task.isCancelled { self?.tick() }
                }
            }
        } else {
            timer?.cancel()
            (timer, timerFor) = (nil, nil)
        }
        if let g = ladder, g.asked != asked {               // don't pick this question again soon
            asked = g.asked
            store.saved.seen[g.id] = g.seen
        }
        if let g = ladder, g.phase == .done, saved?.revision != g.revision, let seat = g.seat {
            saved = (saved?.at ?? clock(), g.revision)
            store.record([.init(at: saved!.at, gameType: "ladder", game: g.id, name: store.name(seat), score: g.takeHome, won: g.won == g.levels)])
        }
        if let g = board, g.phase == .done, saved == nil {
            saved = (clock(), 0)
            let best = g.leaders
            store.record(g.active.map { .init(at: saved!.at, gameType: "jeopardy", game: g.id, name: store.name($0), score: g.scores[$0]!, won: best.contains($0)) })
        }
        send()
    }

    private func send() {
        var game = ladder?.snapshot() ?? board!.snapshot()
        let s = store.saved
        if (game["message"] as? String)?.hasPrefix("Host is reading") == true { game["message"] = "Wait until the pads light up!" }
        if board?.phase == .ddWager, game["picker"] is NSNull { game["message"] = "Daily Double!" }     // the rules mention a host
        game["opens_at"] = (board?.phase == .reading ? opensAt : nil) ?? NSNull()
        game["players"] = (game["players"] as! [[String: Any]]).map { p in
            p.merging(["avatar": store.avatar(p["name"] as! String)?.absoluteString as Any? ?? NSNull()]) { $1 }
        }
        game["settings"] = ["sound_on": s.soundOn, "volume": s.volume, "read_aloud": s.readAloud, "question_timer_s": s.questionTimerS, "final_timer_s": s.finalTimerS,
                            "buzz_timeout_s": Self.buzzS, "open_after_reading": true, "theme": s.theme] as [String: Any]
        game["read"] = read ?? NSNull()
        let state: [String: Any] = [
            "game": game, "theme": store.themes.state(s.theme), "boot": "local",
            "audio": ["available": voice != nil || !recordings.isEmpty],
            "leaderboard": store.leaderboard(ladder != nil ? "ladder" : "jeopardy").map { ["name": $0.name, "avatar": $0.avatar as Any? ?? NSNull(), "games": $0.games, "wins": $0.wins, "best": $0.best] as [String: Any] },
        ]
        guard let d = try? JSONSerialization.data(withJSONObject: state), let new = try? HostState.decode(d) else { return }
        self.state = new
        changed?(new)
    }

    // MARK: reading aloud

    private func updateReading() {
        let now = ladder?.reading ?? board?.reading
        guard now?.moment != readMoment else { return }
        readMoment = now?.moment
        read = nil
        if let now, store.saved.readAloud { start(reading: now.name, now.text) }
        if let board { schedulePads(board) }
    }

    /// The pads light up (in the final, the timer starts) 0.3 s after the clue has been read aloud, or after the time it takes to read it.
    private func schedulePads(_ g: BoardRules) {
        guard g.phase == .reading || g.finalTimerReady else { return opensAt = nil }
        let words = Double(g.reading!.text.split(whereSeparator: \.isWhitespace).count)
        opensAt = clock() + 0.3 + ((read?["ms"] as? Int).map { Double($0) / 1000 } ?? min(10, max(3, 0.35 * words + 1.5)))
    }

    @discardableResult
    private func start(reading name: String, _ text: String) -> Bool {
        guard let r = reading(name, text) else { read = nil; return false }
        readSeq += 1
        read = ["key": r.url.lastPathComponent, "url": r.url.absoluteString, "ms": r.ms, "seq": readSeq, "started": clock()]
        return true
    }

    /// The hub's recording if it was copied, else this device's own voice. Nil when reading is off.
    private func reading(_ name: String, _ text: String) -> (url: URL, ms: Int)? {
        store.saved.readAloud ? recordings[name] ?? voice?.find(Self.sayable(text)) : nil
    }

    /// Everything in the game that has no recording, easiest questions first.
    private func makeVoice() {
        guard let voice, store.saved.readAloud else { return }
        let texts = ladder.map(Self.texts) ?? board?.texts ?? []
        voice.make(texts.filter { recordings[$0.0] == nil }.map { Self.sayable($0.1) })
    }

    private static func texts(_ g: LadderRules) -> [(String, String)] {
        g.questions.indices.sorted { (g.questions[$0].level, $0) < (g.questions[$1].level, $1) }.flatMap { i in
            [("q\(i)", LadderRules.spoken(g.questions[i]))] + g.questions[i].answers.enumerated().map { ("q\(i)-\($0.offset)", $0.element) }
        }
    }

    /// A gap to fill in is read as "blank"; the device's voice knows years, dollars and the like itself.
    static func sayable(_ text: String) -> String { text.replacingOccurrences(of: "_{2,}", with: "blank", options: .regularExpression) }
}

private extension HubAction {
    func text(_ field: String) -> String? {
        if case .string(let s)? = fields[field] { return s }
        return nil
    }
    func number(_ field: String) -> Int? {
        if case .int(let n)? = fields[field] { return n }
        return nil
    }
    func flag(_ field: String) -> Bool? {
        if case .bool(let b)? = fields[field] { return b }
        return nil
    }
}
