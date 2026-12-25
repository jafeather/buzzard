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
/// the timers, reading aloud, names and results.
@MainActor
public final class LocalHub {
    public let store: LocalStore
    public weak var voice: LocalVoice?
    /// Every new state, also when a timer changed it.
    public var changed: ((HostState) -> Void)?
    public private(set) var state: HostState?

    private var rules: LadderRules?
    private let clock: () -> Double
    private let dice: Dice
    private var recordings: [String: (url: URL, ms: Int)] = [:]
    private var timer: Task<Void, Never>?
    private var timerFor: Double?
    private var read: [String: Any]?
    private var readMoment: [Int]?
    private var readSeq = 0
    private var asked = 0
    private var saved: (at: Double, revision: Int)?

    public init(store: LocalStore, dice: Dice = RandomDice(), clock: @escaping () -> Double = { Date().timeIntervalSince1970 }) {
        self.store = store; self.dice = dice; self.clock = clock
    }

    deinit { timer?.cancel() }

    /// Puts a game on its title screen. The same player usually goes again, so they stay in the seat.
    public func load(_ id: String) throws {
        guard let data = store.data(id),
              let g = LadderRules(data, id: id, timerS: Double(store.saved.questionTimerS), seen: store.saved.seen[id] ?? [:], dice: dice, clock: clock)
        else { throw HubError.refused("That game isn't on this device any more.") }
        g.names = names
        if let last = rules?.seat ?? rules?.joined { g.join(last) }
        rules = g
        recordings = store.voice(id)
        g.pace = { [weak self, weak g] text, step in
            guard let self, let g, let name = g.recording(step), let r = self.reading(name, step == 0 ? g.spoken : text) else {
                return LadderRules.defaultPace(text, step)
            }
            return Double(r.ms) / 1000 + 0.35
        }
        (read, readMoment, asked, saved) = (nil, nil, 0, nil)
        makeVoice()
        update()
    }

    /// Leaves the game: nothing of it is kept, except which questions were shown.
    public func close() {
        timer?.cancel()
        (timer, timerFor, rules, state, read, readMoment) = (nil, nil, nil, nil, nil, nil)
    }

    private var names: [String: String] { Dictionary(uniqueKeysWithValues: LocalPlayer.ids.map { ($0, store.name($0)) }) }

    // MARK: actions

    public func act(_ a: HubAction) throws {
        if a.name == "load" { return try load(a.text("game_id") ?? "") }
        if a.name == "settings" { return change(a) }
        guard let g = rules else { throw HubError.refused("Choose a game first.") }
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
        case "read_replay":
            guard g.reading != nil else { throw HubError.refused("There's no question on screen to read.") }
            guard store.saved.readAloud else { throw HubError.refused("Reading aloud is off.") }
            guard start(reading: g.recording(0)!, g.spoken) else { throw HubError.refused("There's no voice for this question yet.") }
        case "read_stop": read = nil
        default: throw HubError.refused("That needs a Buzzard hub.")
        }
        update()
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
            rules?.timerS = Double(store.saved.questionTimerS)
        }
        if case .string(let v)? = a.fields["theme"] { store.saved.theme = v }
        update()
    }

    // MARK: after every change

    /// Runs the game's next step if it's due. The timer calls it, and tests do with their own clock.
    func tick() {
        timerFor = nil
        rules?.tick()
        update()
    }

    private func update() {
        guard let g = rules else { return }
        updateReading(g)
        if let due = g.nextDue {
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
        if g.asked != asked {                               // don't pick this question again soon
            asked = g.asked
            store.saved.seen[g.id] = g.seen
        }
        if g.phase == .done, saved?.revision != g.revision, let seat = g.seat {
            saved = (saved?.at ?? clock(), g.revision)
            store.record(.init(at: saved!.at, gameType: "ladder", game: g.id, name: store.name(seat), score: g.takeHome, won: g.won == g.levels))
        }
        send(g)
    }

    private func send(_ g: LadderRules) {
        var game = g.snapshot()
        let s = store.saved
        game["players"] = (game["players"] as! [[String: Any]]).map { p in
            p.merging(["avatar": store.avatar(p["name"] as! String)?.absoluteString as Any? ?? NSNull()]) { $1 }
        }
        game["settings"] = ["sound_on": s.soundOn, "volume": s.volume, "read_aloud": s.readAloud, "question_timer_s": s.questionTimerS, "theme": s.theme] as [String: Any]
        game["read"] = read ?? NSNull()
        let state: [String: Any] = [
            "game": game, "theme": store.themes.state(s.theme), "boot": "local",
            "audio": ["available": voice != nil || !recordings.isEmpty],
            "leaderboard": store.leaderboard.map { ["name": $0.name, "avatar": $0.avatar as Any? ?? NSNull(), "games": $0.games, "wins": $0.wins, "best": $0.best] as [String: Any] },
        ]
        guard let d = try? JSONSerialization.data(withJSONObject: state), let new = try? HostState.decode(d) else { return }
        self.state = new
        changed?(new)
    }

    // MARK: reading aloud

    private func updateReading(_ g: LadderRules) {
        let now = g.reading
        guard now?.moment != readMoment else { return }
        readMoment = now?.moment
        read = nil
        if let now, store.saved.readAloud { start(reading: now.name, now.text) }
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
        guard let g = rules, let voice, store.saved.readAloud else { return }
        voice.make(g.questions.indices.sorted { (g.questions[$0].level, $0) < (g.questions[$1].level, $1) }.flatMap { i in
            [("q\(i)", LadderRules.spoken(g.questions[i]))] + g.questions[i].answers.enumerated().map { ("q\(i)-\($0.offset)", $0.element) }
        }.filter { recordings[$0.0] == nil }.map { Self.sayable($0.1) })
    }

    /// A gap to fill in is read as "blank"; the device's voice knows years, dollars and the like itself.
    static func sayable(_ text: String) -> String { text.replacingOccurrences(of: "_{2,}", with: "blank", options: .regularExpression) }
}

private extension HubAction {
    func text(_ field: String) -> String? {
        if case .string(let s)? = fields[field] { return s }
        return nil
    }
}
