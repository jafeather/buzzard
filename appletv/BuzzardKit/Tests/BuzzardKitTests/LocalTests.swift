import XCTest
@testable import BuzzardKit

/// Playing without a hub: what's kept on the device, and whole climbs through LocalHub.
@MainActor
final class LocalTests: XCTestCase {
    private final class FakeVoice: LocalVoice {
        var asked: [String] = []
        func find(_ text: String) -> (url: URL, ms: Int)? { asked.contains(text) ? (URL(fileURLWithPath: "/voice/own.caf"), 2000) : nil }
        func make(_ texts: [String]) { asked = texts }
    }

    private nonisolated static var software: URL {
        FixtureTests.dir.deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("software/buzzard")
    }
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent("buzzard-\(UUID().uuidString)")
    private var now = 1_800_000_000.0

    private func store() -> LocalStore {
        LocalStore(root: root, builtin: Self.software.appendingPathComponent("games"), themes: Self.software.appendingPathComponent("static/themes"))
    }
    private func hub(_ s: LocalStore) -> LocalHub { LocalHub(store: s, clock: { [unowned self] in now }, uptime: { [unowned self] in ns }) }
    private var ns: Int { Int((now - 1_799_999_000) * 1000) * 1_000_000 }

    /// Lets the clock run until players have to do something.
    private func wait(_ h: LocalHub, for phase: Phase) throws {
        for _ in 0..<50 where h.state?.game.phase != phase { now += 5; h.tick() }
        XCTAssertEqual(h.state?.game.phase, phase)
    }

    private func answer(_ h: LocalHub, right: Bool) throws {
        try wait(h, for: .choosing)
        let l = try XCTUnwrap(h.state?.game.ladder)
        try h.act(.answer(right ? l.correct! : l.choices.first { $0.id != l.correct }!.id))
        try h.act(.lock)
        try wait(h, for: .result)
    }

    private func gameCopy(_ id: String = "from-the-hub", voice: [String] = ["q0", "q0-0"]) throws -> GameCopy {
        let game = try Data(contentsOf: Self.software.appendingPathComponent("games/family-quiz-ladder.json"))
        return GameCopy(id: id, game: game, readings: Dictionary(uniqueKeysWithValues: voice.map { ($0, .init(type: "mp3", ms: 3000, data: Data([1, 2]))) }),
                        players: [.init(id: "R", name: "Dad", handicapMs: 200, picture: .init(file: "abc123.webp", data: Data([3]))), .init(id: "G", name: "Green"),
                                  .init(id: "B", name: "Emma")])
    }

    func testAWholeClimbIsRemembered() async throws {
        let s = store(), h = hub(s)
        s.setName("G", "  Emma ")
        try h.act(.load("family-quiz-ladder"))
        guard case .ladderTitle(_, 15, nil, _) = TVFrame.from(try XCTUnwrap(h.state).hub).screen else { return XCTFail("no title screen") }
        try h.act(.join("G", true))
        try h.act(.start)
        for n in 1...15 {
            try answer(h, right: true)
            XCTAssertEqual(h.state?.game.ladder?.won, n)
            try h.act(.next)
        }
        XCTAssertEqual(h.state?.game.phase, .done)
        guard case .ladderDone(let end) = TVFrame.from(h.state!.hub).screen else { return XCTFail("no end screen") }
        XCTAssertEqual(end.takeHome, 1_000_000)
        XCTAssertEqual(end.seat?.name, "Emma")

        let later = store()                                 // the app was closed in between
        XCTAssertEqual(later.leaderboard("ladder"), [LeaderRow(name: "Emma", games: 1, wins: 1, best: 1_000_000)])
        XCTAssertEqual(later.name("G"), "Emma")
        XCTAssertEqual(later.saved.seen["family-quiz-ladder"]?.count, 15)

        // The next climb asks the questions that weren't shown, and Emma still has the seat.
        try h.act(.load("family-quiz-ladder"))
        XCTAssertEqual(h.state?.game.player("G")?.joined, true)
        try h.act(.start)
        XCTAssertEqual(store().saved.seen["family-quiz-ladder"]?.count, 16)
    }

    func testAFixedResultReplacesTheOldOne() async throws {
        let s = store(), h = hub(s)
        s.setName("R", "Dad")
        try h.act(.load("family-quiz-ladder")); try h.act(.join("R", true)); try h.act(.start)
        try answer(h, right: false)
        try h.act(.next)
        XCTAssertEqual(s.leaderboard("ladder").first?.best, 0)
        try h.act(.acceptAnswer)
        try h.act(.next)
        try wait(h, for: .choosing)
        try h.act(.walkAway); try h.act(.next)
        XCTAssertEqual(s.leaderboard("ladder"), [LeaderRow(name: "Dad", games: 1, wins: 0, best: 100)])
    }

    private func board(_ s: LocalStore, final: Bool = false) throws {
        var game: [String: Any] = ["title": "Two clues", "daily_doubles": 0, "categories": [["name": "Space", "clues": [
            ["value": 200, "clue": "The planet we live on", "response": "What is Earth?"], ["value": 400, "clue": "The closest star to us", "response": "What is the Sun?"]]]]]
        if final { game["final"] = ["category": "Oceans", "clue": "The largest one", "response": "What is the Pacific?"] }
        try s.keep(GameCopy(id: "two-clues", game: JSONSerialization.data(withJSONObject: game), readings: [:], players: []))
    }

    func testABoardGameWithBuzzPads() async throws {
        let s = store(), h = hub(s), voice = FakeVoice()
        h.voice = voice
        s.setName("R", "Dad"); s.setName("G", "Emma")
        try board(s, final: true)
        try h.act(.load("two-clues"))
        XCTAssertEqual(voice.asked, ["The planet we live on", "The closest star to us", "The final category is: Oceans", "The largest one"])
        try h.act(.join("R", true)); try h.act(.join("G", true)); try h.act(.start)
        try h.act(.select(0, 0))
        XCTAssertEqual(h.state?.game.phase, .reading)
        XCTAssertEqual(try XCTUnwrap(h.state?.game.opensAt), now + 2.3, accuracy: 0.001)       // the reading, and a moment
        XCTAssertEqual(CouchStep(h.state!.game, checking: false), .reading(byItself: true))
        now += 2.2; h.tick()
        h.press("R", at: ns)                                // too early: locked out for a quarter second
        XCTAssertEqual(h.state?.game.message, "Dad buzzed too early!")
        XCTAssertEqual(h.state?.game.event?.type, "early")
        now += 0.11; h.tick()
        XCTAssertEqual(h.state?.game.phase, .open)
        h.press("R", at: ns)
        XCTAssertEqual(h.state?.game.phase, .open)
        h.press("B", at: ns)                                // blue isn't playing
        XCTAssertEqual(h.state?.game.phase, .open)
        h.press("G", at: ns)
        XCTAssertEqual(h.state?.game.winner, "G")
        try h.act(.correct); try h.act(.board)

        // Nobody buzzes: time runs out.
        try h.act(.select(0, 1))
        now += 2.4; h.tick()
        XCTAssertEqual(h.state?.game.phase, .open)
        now += 5; h.tick()
        XCTAssertEqual(h.state?.game.phase, .reveal)
        XCTAssertEqual(h.state?.game.answerShown, false)
        try h.act(.reveal); try h.act(.board)

        XCTAssertEqual(h.state?.game.phase, .finalWager)
        XCTAssertNotNil(h.state?.game.read)
        try h.act(.finalWager("G", 150)); try h.act(.finalClue)

        // The timer starts by itself once the clue has been read.
        XCTAssertEqual(h.state?.game.final?.timer, .ready)
        XCTAssertNil(h.state?.game.opensAt)
        now += 2.4; h.tick()
        XCTAssertEqual(h.state?.game.final?.timer, .running)
        XCTAssertEqual(try XCTUnwrap(h.state?.game.deadline), now + 30, accuracy: 0.001)
        now += 30; h.tick()
        XCTAssertEqual(h.state?.game.final?.timer, .up)
        XCTAssertEqual(h.state?.game.message, "Time's up!")
        try h.act(.finalJudge("G", true))
        XCTAssertEqual(h.state?.game.phase, .done)
        let table = [LeaderRow(name: "Emma", games: 1, wins: 1, best: 350), LeaderRow(name: "Dad", games: 1, wins: 0, best: 0)]
        XCTAssertEqual(store().leaderboard("jeopardy"), table)
        XCTAssertEqual(h.state?.hub.leaderboard, table)
        XCTAssertTrue(s.leaderboard("ladder").isEmpty)
        try h.act(.load("two-clues"))
        XCTAssertEqual(h.state?.game.players.map(\.joined), [true, true, false, false])
    }

    func testAMissEndsTheClueAndHeadStartsCount() async throws {
        let s = store(), h = hub(s)
        s.setName("R", "Dad")
        s.setHandicap("Dad", 300)
        try board(s)
        try h.act(.load("two-clues")); try h.act(.start); try h.act(.select(0, 0))
        XCTAssertEqual(try XCTUnwrap(h.state?.game.opensAt), now + 3.55, accuracy: 0.001)      // no voice: time to read five words
        now += 3.6; h.tick()
        h.press("R", at: ns)
        XCTAssertEqual(h.state?.game.phase, .open)          // Dad's touch waits
        now += 0.2
        h.press("Y", at: ns)
        XCTAssertEqual(h.state?.game.winner, "Y")
        for a in Couch.missed { try h.act(a) }
        XCTAssertEqual(h.state?.game.phase, .reveal)
        XCTAssertEqual(h.state?.game.player("Y")?.score, -200)
        try h.act(.board); try h.act(.select(0, 1))
        now += 5; h.tick()
        h.press("R", at: ns)
        XCTAssertEqual(h.state?.game.phase, .open)
        now += 0.31; h.tick()
        XCTAssertEqual(h.state?.game.winner, "R")           // alone, it just takes a little longer
    }

    func testAnIPhoneHasOnlyQuizLadders() async throws {
        let s = LocalStore(root: root, builtin: Self.software.appendingPathComponent("games"), themes: nil, boards: false)
        XCTAssertEqual(s.games.map(\.id), ["family-quiz-ladder"])
    }

    func testPlayersWithoutANameArentRanked() async throws {
        let s = store(), h = hub(s)
        try h.act(.load("family-quiz-ladder")); try h.act(.join("Y", true)); try h.act(.start)
        try answer(h, right: false); try h.act(.next)
        XCTAssertTrue(s.leaderboard("ladder").isEmpty)
    }

    func testReadingAloud() async throws {
        let s = store(), h = hub(s), voice = FakeVoice()
        h.voice = voice
        try s.keep(gameCopy(voice: []))
        try h.act(.load("from-the-hub"))
        XCTAssertEqual(voice.asked.count, 150)              // 30 questions with 4 answers each
        XCTAssertNil(h.state?.game.read)
        try h.act(.start)
        XCTAssertEqual(h.state?.game.read?.seq, 1)
        XCTAssertEqual(h.state?.game.read?.url, "file:///voice/own.caf")
        now += 1.9; h.tick()
        XCTAssertEqual(h.state?.game.ladder?.shown, 0)      // the question is still being read
        now += 0.5; h.tick()
        XCTAssertEqual(h.state?.game.ladder?.shown, 1)
        XCTAssertEqual(h.state?.game.read?.seq, 2)
        try h.act(.readReplay)
        XCTAssertEqual(h.state?.game.read?.seq, 3)
        try h.act(.settings("read_aloud", false))
        XCTAssertNil(h.state?.game.read)
        XCTAssertThrowsError(try h.act(.readReplay))
        XCTAssertFalse(store().saved.readAloud)
    }

    func testTheHubsRecordingsComeFirst() async throws {
        let s = store(), h = hub(s), voice = FakeVoice()
        h.voice = voice
        let all = (0..<30).flatMap { q in ["q\(q)"] + (0..<4).map { "q\(q)-\($0)" } }
        try s.keep(gameCopy(voice: all))
        try h.act(.load("from-the-hub")); try h.act(.start)
        XCTAssertTrue(voice.asked.isEmpty)
        let url = try XCTUnwrap(URL(string: h.state?.game.read?.url ?? ""))
        XCTAssertEqual(try Data(contentsOf: url), Data([1, 2]))
        XCTAssertEqual(h.state?.game.read?.ms, 3000)
    }

    func testKeepingAGame() async throws {
        let s = store()
        XCTAssertEqual(s.games.map(\.id), ["family-quiz-ladder", "family-starter", "middle-school-challenge"])
        s.setName("B", "Sam")
        let c = try gameCopy()
        try s.keep(c)
        XCTAssertEqual(s.games.map(\.kept), [true, false, false, false])
        XCTAssertEqual(s.games[0].recordings, 2)
        XCTAssertNotNil(s.kept("from-the-hub"))
        XCTAssertNil(s.kept("family-quiz-ladder"))
        XCTAssertTrue(s.matches(c.game, "from-the-hub"))
        XCTAssertFalse(s.matches(Data(#"{"title": "Changed"}"#.utf8), "from-the-hub"))
        XCTAssertEqual(s.handicap("Dad"), 200)
        XCTAssertEqual(LocalPlayer.ids.map(s.name), ["Dad", "Green", "Sam", "Yellow"])      // a name typed here stays
        XCTAssertEqual(try Data(contentsOf: XCTUnwrap(s.avatar("Dad"))), Data([3]))

        // One that can't be played, or with an odd id, changes nothing.
        XCTAssertThrowsError(try s.keep(GameCopy(id: "from-the-hub", game: Data("{}".utf8), readings: [:], players: [])))
        XCTAssertThrowsError(try s.keep(GameCopy(id: "../../oops", game: c.game, readings: [:], players: [])))
        XCTAssertTrue(s.matches(c.game, "from-the-hub"))
        s.remove("from-the-hub")
        XCTAssertFalse(s.games.contains(where: \.kept))
    }

    func testGapsAreReadAsBlank() async {
        XCTAssertEqual(LocalHub.sayable("Twinkle, twinkle, little ____."), "Twinkle, twinkle, little blank.")
    }

    func testThemesByDate() async throws {
        let t = store().themes
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "America/New_York")!
        func id(_ y: Int, _ m: Int, _ d: Int, _ choice: String = "auto") -> String {
            t.id(choice, on: cal.date(from: DateComponents(year: y, month: m, day: d, hour: 21))!, calendar: cal)
        }
        XCTAssertEqual(id(2026, 12, 25), "christmas")
        XCTAssertEqual(id(2027, 1, 1), "newyear")
        XCTAssertEqual(id(2027, 3, 28), "easter")
        XCTAssertEqual(id(2027, 3, 29), "classic")
        XCTAssertEqual(id(2027, 11, 25), "thanksgiving")
        XCTAssertEqual(id(2027, 9, 9), "classic")
        XCTAssertEqual(id(2027, 9, 9, "halloween"), "halloween")
        XCTAssertEqual(id(2026, 12, 25, "no-such-theme"), "christmas")
        XCTAssertFalse(t.choices.contains { $0.id == "birthday" })
        // Its pictures are files that exist.
        let logo = try XCTUnwrap((t.state("halloween")["assets"] as? [String: String])?["logo"])
        XCTAssertTrue(FileManager.default.fileExists(atPath: URL(string: logo)!.path))
    }

    /// Against a running hub in simulator mode with a beep for a voice (HUB_ADDRESS), like the app's UI tests.
    func testCopyingFromAHub() async throws {
        guard let a = ProcessInfo.processInfo.environment["HUB_ADDRESS"], let url = URL(string: a) else { throw XCTSkip("no HUB_ADDRESS") }
        let c = try await HubAPI(base: url).copy("family-quiz-ladder", players: [])
        XCTAssertEqual(c.readings.count, 150)
        let s = store()
        try s.keep(c)
        XCTAssertTrue(s.matches(c.game, "family-quiz-ladder"))
        XCTAssertEqual(s.kept("family-quiz-ladder")?.recordings, 150)
    }
}
