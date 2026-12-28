#if canImport(FoundationNetworking)
import FoundationNetworking
#endif
import XCTest
@testable import BuzzardKit

/// The host app's rules (which buttons work when, what they send), against the hub's real states.
final class HostTests: XCTestCase {
    func load(_ name: String) throws -> HostState {
        let dir = FixtureTests.dir
        let files = try FileManager.default.contentsOfDirectory(atPath: dir.path)
        let file = try XCTUnwrap(files.first { $0.dropFirst(3) == "\(name).json" }, "no fixture \(name)")
        return try HostState.decode(Data(contentsOf: dir.appendingPathComponent(file)))
    }
    func screen(_ name: String) throws -> HostScreen { HostScreen(try load(name).game) }
    func ladder(_ name: String) throws -> LadderControls { try XCTUnwrap(LadderControls(try load(name).game)) }
    func json(_ s: String) -> Data { Data(s.utf8) }

    func testStateHasTheLibraryAndTheHostsFields() throws {
        let s = try load("board")
        XCTAssertEqual(s.games.map(\.id), ["family-quiz-ladder", "family-starter", "fixture-night", "middle-school-challenge"])
        XCTAssertEqual(s.games[0].summary, "ages 8 and up · mixed · Quiz ladder · 15 levels · 30 questions · built-in")
        XCTAssertEqual(s.games[2].summary, "2 categories · 5 clues")
        XCTAssertEqual(s.game.id, "fixture-night")
        XCTAssertNotNil(s.game.catchUp)
        XCTAssertFalse(s.audio.available)
        XCTAssertGreaterThan(try XCTUnwrap(s.game.player("R")).maxWager, 0)
    }

    func testTitle() throws {
        let t = try screen("title")
        XCTAssertTrue(t.canStart); XCTAssertFalse(t.playing); XCTAssertFalse(t.showsClueButtons); XCTAssertFalse(t.canPick)
    }

    func testClueButtonsFollowTheGame() throws {
        // [open, judge, reveal, back, fix, pick]
        let want: [(String, [Bool])] = [
            ("board", [false, false, false, false, false, true]),
            ("reading", [true, false, true, false, false, false]),
            ("open", [false, false, true, false, false, false]),
            ("answering", [false, true, true, false, false, false]),
            ("after-wrong", [false, false, true, false, false, false]),
            ("reveal", [false, false, false, true, true, false]),
        ]
        for (name, buttons) in want {
            let h = try screen(name)
            XCTAssertEqual([h.canOpen, h.canJudge, h.canReveal, h.canGoBack, h.canFix, h.canPick], buttons, name)
            XCTAssertTrue(h.showsClueButtons, name)
        }
    }

    func testTheHostSeesTheAnswerAndItsSources() throws {
        let h = try screen("reading")
        XCTAssertEqual(h.clue, "$200: The planet we live on")
        XCTAssertEqual(h.answer, "What is Earth?")
        XCTAssertEqual(h.check?.refs?.sources.map(\.title), ["Earth (Wikipedia)"])
        XCTAssertEqual(h.check?.wikipedia?.absoluteString, "https://en.wikipedia.org/w/index.php?search=Earth")
        XCTAssertNil(try screen("board").answer)
        XCTAssertNil(try screen("board").check)
    }

    func testFinal() throws {
        let w = try screen("final-wager")
        XCTAssertFalse(w.showsClueButtons); XCTAssertNil(w.check)
        let c = try screen("final-clue")
        XCTAssertEqual(c.answer, "What is the Pacific?"); XCTAssertNotNil(c.check)
        let d = try screen("done")
        XCTAssertFalse(d.playing); XCTAssertFalse(d.showsClueButtons)
    }

    func testLadderControls() throws {
        XCTAssertNil(LadderControls(try load("board").game))
        XCTAssertFalse(try screen("ladder-choosing").showsClueButtons)
        let q = try ladder("ladder-question")
        XCTAssertFalse(q.answers.contains(where: \.enabled)); XCTAssertFalse(q.canWalk)
        let c = try ladder("ladder-choosing")
        XCTAssertEqual(c.answers.count, 4)
        XCTAssertTrue(c.answers.allSatisfy(\.enabled)); XCTAssertFalse(c.canLock); XCTAssertTrue(c.canWalk)
        XCTAssertEqual(c.lifelines.map(\.enabled), [true, true, false])      // the fixture has no spare to swap to
        let s = try ladder("ladder-selected")
        XCTAssertTrue(s.canLock); XCTAssertEqual(s.answers.filter(\.selected).count, 1)
        let f = try ladder("ladder-fifty")
        XCTAssertEqual(f.answers.filter(\.gone).count, 2)
        XCTAssertFalse(f.answers.contains { $0.gone && $0.enabled }); XCTAssertFalse(f.lifelines[0].enabled)
        XCTAssertFalse(try ladder("ladder-locked").canLock)
        let r = try ladder("ladder-right")
        XCTAssertTrue(r.over); XCTAssertEqual(r.nextTitle, "Next question"); XCTAssertFalse(r.canAccept)
        let w = try ladder("ladder-wrong")
        XCTAssertEqual(w.nextTitle, "Finish"); XCTAssertTrue(w.canAccept)
        XCTAssertEqual(w.answers.filter(\.right).count, 1); XCTAssertFalse(w.answers.contains { $0.right && $0.selected })
        XCTAssertFalse(try ladder("ladder-locked").answers.contains(where: \.right))      // not given away early
        XCTAssertTrue(try ladder("ladder-done").canAccept); XCTAssertTrue(try ladder("ladder-done").answers.isEmpty)
    }

    func testFixingAResult() throws {
        let g = try load("reveal").game
        var f = try XCTUnwrap(ResultFix(g, category: 0, clue: 0))
        XCTAssertEqual(f.results, ["G": false])
        XCTAssertTrue(f.stillValid(g))
        f.set("G", true); f.set("R", true)                  // only one can be right
        XCTAssertEqual(f.results, ["G": false, "R": true])
        XCTAssertEqual(f.summary(g), "Result: Dad +$200, Emma \u{2212}$200")
        XCTAssertEqual(f.action.fields["results"], .object(["G": false, "R": true]))
        XCTAssertNil(f.action.fields["amount"])
        f.set("G", nil); f.set("R", nil)
        XCTAssertEqual(f.summary(g), "Result: nobody answered (no points).")
        XCTAssertNil(ResultFix(g, category: 9, clue: 0))
        XCTAssertFalse(try XCTUnwrap(ResultFix(g, category: 1, clue: 0)).stillValid(g))
    }

    func testFixingADailyDoubleKeepsOnePlayerAndTheWager() throws {
        let g = try load("daily-double-correct").game
        var f = try XCTUnwrap(ResultFix(g, category: 0, clue: 1))
        XCTAssertTrue(f.dailyDouble); XCTAssertEqual(f.wager, 300)
        f.set("G", false)
        XCTAssertEqual(f.results, ["G": false])
        XCTAssertEqual(f.action.fields["amount"], .int(300))
    }

    func testActionsSendWhatTheHubExpects() throws {
        let data = try JSONEncoder().encode(HubAction.select(1, 2).body)
        let o = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        XCTAssertEqual(o["action"] as? String, "select")
        XCTAssertEqual(o["category"] as? Int, 1); XCTAssertEqual(o["clue"] as? Int, 2)
        XCTAssertEqual(HubAction.join("R", false).name, "leave")
        XCTAssertEqual(HubAction.settings("volume", 40).fields, ["volume": 40])
    }

    func testAddressesEscapeNames() throws {
        let api = HubAPI(base: URL(string: "http://buzzard.local:8765")!)
        XCTAssertEqual(api.url(["api", "wifi", "Mom & Dad/5G"]).absoluteString,
                       "http://buzzard.local:8765/api/wifi/Mom%20%26%20Dad%2F5G")
        XCTAssertEqual(api.url(["api", "wifi"], query: ["scan": "true"]).absoluteString, "http://buzzard.local:8765/api/wifi?scan=true")
        XCTAssertEqual(HubConnection(base: api.base, page: "host").socketURL.absoluteString, "ws://buzzard.local:8765/ws?page=host&audio=apple")
    }

    func testAPairedDeviceSendsItsKey() {
        let base = URL(string: "http://buzzard.local")!
        XCTAssertEqual(HubConnection(base: base, page: "host", key: "bh_x").request.value(forHTTPHeaderField: "Authorization"), "Bearer bh_x")
        XCTAssertNil(HubConnection(base: base, page: "host").request.value(forHTTPHeaderField: "Authorization"))
    }

    /// A hub that lets only paired phones host sends the others "host": false and what a TV shows.
    func testAHubSaysWhenToPair() throws {
        let game = #""game": {"game_id": "a", "phase": "board", "settings": {"pair_to_host": true}, "clue": {"clue": "c", "response": ""}}"#
        let away = try HostState.decode(json(#"{"host": false, "maker": null, "cloud": null, \#(game)}"#))
        XCTAssertTrue(away.needsPairing); XCTAssertEqual(away.game.settings.pairToHost, true); XCTAssertNil(away.maker)
        XCTAssertFalse(try HostState.decode(json("{\(game)}")).needsPairing)
        XCTAssertNil(try HostState.decode(json(#"{"game": {}}"#)).game.settings.pairToHost)       // an older hub
    }

    func testErrorsReadLikeTheHubsWords() {
        XCTAssertEqual(HubError.from(status: 400, json(#"{"detail": "volume must be 0 to 100"}"#)), .refused("volume must be 0 to 100"))
        XCTAssertEqual(HubError.from(status: 422, json(#"{"detail": {"giveaways": ["a", "b"]}}"#)), .giveaways(["a", "b"]))
        XCTAssertEqual(HubError.from(status: 500, Data()), .refused("The hub answered with an error (500)."))
    }

    func testOnlyWebLinksAreOpened() throws {
        let r = try JSONDecoder().decode(References.self, from: json(
            #"{"sources": [{"url": "javascript:alert(1)"}, {"url": "https://www.nasa.gov/x"}], "image": "file:///etc/passwd"}"#))
        XCTAssertEqual(r.sources.map(\.title), ["nasa.gov"]); XCTAssertNil(r.image)
        let plain = try JSONDecoder().decode(References.self, from: json(#"{"sources": ["https://a.example/b"]}"#))
        XCTAssertEqual(plain.sources.count, 1)
    }

    func testPlayedGames() throws {
        let g = try JSONDecoder().decode(GameInfo.self, from: json(#"{"id": "a", "played_at": 1000.5, "archives_at": 173800.5}"#))
        XCTAssertEqual(g.playedAt, Date(timeIntervalSince1970: 1000.5))
        XCTAssertEqual(g.archivesAt, Date(timeIntervalSince1970: 173800.5))
        let new = try JSONDecoder().decode(GameInfo.self, from: json(#"{"id": "b", "played_at": null, "archives_at": null}"#))
        XCTAssertNil(new.playedAt); XCTAssertNil(new.archivesAt)
        let oldHub = try JSONDecoder().decode(GameInfo.self, from: json(#"{"id": "c"}"#))
        XCTAssertNil(oldHub.playedAt)
    }

    func testUnfinishedGames() throws {
        XCTAssertEqual(try load("title").unfinished, [])
        let g = try JSONDecoder().decode([UnfinishedGame].self, from: json(#"""
        [{"play_id": "a1", "at": 1000.5, "game_id": "g", "game_type": "jeopardy", "title": "Family Starter", "played": 12, "clues": 30,
          "players": [{"id": "R", "name": "Dad", "color": "#e53935", "score": -200}]},
         {"play_id": "b2", "at": 900, "title": "Climb", "played": 7, "clues": null, "players": []}]
        """#))
        XCTAssertEqual(g.map(\.progress), ["12 of 30 clues played", "Question 7"])
        XCTAssertEqual(g[0].at, Date(timeIntervalSince1970: 1000.5))
        XCTAssertEqual(g[0].players.map(\.score), [-200])
        XCTAssertEqual(HubAction.resume(g[0].id).fields, ["play_id": "a1"])
    }

    func testSavedGamePreview() throws {
        let g = try JSONDecoder().decode(SavedGame.self, from: json(#"""
        {"title": "T", "categories": [{"name": "A", "clues": [{"value": 200, "clue": "c", "response": "r", "daily_double": true}]}],
         "final": {"category": "F", "clue": "fc", "response": "fr"}}
        """#))
        XCTAssertEqual(g.sections.map(\.title), ["A", "Final: F"])
        XCTAssertTrue(g.sections[0].entries[0].dailyDouble)
        let l = try JSONDecoder().decode(SavedGame.self, from: json(#"""
        {"title": "L", "questions": [{"level": 2, "question": "q2", "correct": "x", "wrong": ["a", "b", "c"]},
                                     {"level": 1, "question": "q1", "correct": "y", "wrong": []}]}
        """#))
        XCTAssertEqual(l.sections.map(\.title), ["Level 1", "Level 2"])
        XCTAssertEqual(l.sections[1].entries[0].wrong.count, 3)
        XCTAssertEqual(g.sections.flatMap(\.entries).map(\.key), ["c1q1", "final"])
        XCTAssertEqual(l.sections.flatMap(\.entries).map(\.key), ["q2", "q1"])     // in the file's order, not the screen's
    }

    func testAudioInWords() throws {
        func p(_ s: String) throws -> AudioState.Progress { try JSONDecoder().decode(AudioState.Progress.self, from: json(s)) }
        XCTAssertEqual(try p(#"{"ready": 12, "total": 31, "making": true}"#).text, "Making audio… 12 of 31")
        XCTAssertEqual(try p(#"{"ready": 31, "total": 31}"#).text, "Audio ready")
        XCTAssertNil(try p(#"{"ready": 0, "total": 31}"#).tag)
    }

    func testAGameBriefSendsAgesAndNeverNames() throws {
        XCTAssertEqual(try load("board").maker?.phase, .idle)
        let f = try JSONDecoder().decode(MakeForm.self, from: json(
            #"{"seats": ["Emma"], "players": ["Emma", "Dad", "Kim"], "ages": {"Emma": 9, "Dad": "adult", "Kim": 44}}"#))
        var b = GameBrief()
        b.fill(f)
        XCTAssertEqual(b.players.map(\.plays), [true, false, false])
        XCTAssertEqual(b.players.map(\.age), [.years(9), .adult, .adult])
        b.players[1].plays = true
        b.add(" Sam "); b.add("Sam"); b.add(" ")
        XCTAssertEqual(b.players.count, 4); XCTAssertEqual(b.missingAge, "Sam")
        b.players[3].age = .years(7)
        XCTAssertNil(b.missingAge)
        b.topics = "volcanoes, 90s music\n\nLego; "
        b.kind = .quick
        let sent = String(decoding: try JSONEncoder().encode(b.body), as: UTF8.self)
        for name in ["Emma", "Dad", "Sam", "Kim"] { XCTAssertFalse(sent.contains(name)) }
        let o = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(sent.utf8)) as? [String: Any])
        XCTAssertEqual(o["topics"] as? [String], ["volcanoes", "90s music", "Lego"])
        XCTAssertEqual((o["ages"] as? [Any])?.map { "\($0)" }, ["9", "adult", "7"])
        XCTAssertEqual(o["size"] as? String, "quick"); XCTAssertEqual(o["game_type"] as? String, "jeopardy")
    }

    func testMakerState() throws {
        let m = try JSONDecoder().decode(MakerState.self, from: json(
            #"{"phase": "choose", "step": "", "categories": [{"name": "A", "about": "a"}], "spares": [], "connected": true, "left_today": 9}"#))
        XCTAssertEqual(m.phase, .choose); XCTAssertFalse(m.working); XCTAssertEqual(m.categories.map(\.name), ["A"])
        let w = try JSONDecoder().decode(MakerState.self, from: json(#"{"phase": "writing", "step": "Fixing 2 questions…"}"#))
        XCTAssertTrue(w.working); XCTAssertFalse(w.connected)
    }

    func testOnlyTheSignInReplyIsPassedOn() {
        XCTAssertEqual(SignInReply.address(from: json("GET /auth/callback?code=a&state=b HTTP/1.1\r\nHost: 127.0.0.1:1455\r\n\r\n")),
                       "http://127.0.0.1:1455/auth/callback?code=a&state=b")
        XCTAssertNil(SignInReply.address(from: json("GET /favicon.ico HTTP/1.1\r\n\r\n")))
        XCTAssertNil(SignInReply.address(from: json("POST /auth/callback?code=a HTTP/1.1\r\n\r\n")))
        XCTAssertNil(SignInReply.address(from: Data([0xff, 0x00])))
    }

    #if canImport(Darwin)                   // Linux's URLSession ignores a request's time limit
    /// Something that accepts the connection and never answers must not hold the app up for a minute.
    func testAHubThatNeverAnswersIsGivenUpOn() async throws {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        defer { close(fd) }
        var a = sockaddr_in()
        a.sin_family = sa_family_t(AF_INET)
        a.sin_addr.s_addr = inet_addr("127.0.0.1")
        var size = socklen_t(MemoryLayout<sockaddr_in>.size)
        let bound = withUnsafeMutablePointer(to: &a) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { Darwin.bind(fd, $0, size) == 0 && listen(fd, 5) == 0 && getsockname(fd, $0, &size) == 0 }
        }
        XCTAssertTrue(bound)
        let base = try XCTUnwrap(URL(string: "http://127.0.0.1:\(UInt16(bigEndian: a.sin_port))"))
        let start = Date()
        let there = await HubAPI(base: base).answers(within: 1)
        XCTAssertFalse(there)
        let c = HubConnection(base: base, page: "host")
        c.giveUpAfter = 1
        for await update in c.hostStates() {
            guard case .disconnected = update else { continue }
            break
        }
        c.stop()
        XCTAssertLessThan(Date().timeIntervalSince(start), 10)
    }
    #endif

    func testTypedAddresses() {
        XCTAssertEqual(SavedHub.from(typed: " buzzard.local ")?.url.absoluteString, "http://buzzard.local")
        XCTAssertEqual(SavedHub.from(typed: "192.168.1.20:8000/host")?.url.absoluteString, "http://192.168.1.20:8000")
        XCTAssertEqual(SavedHub.from(typed: "s1.example.com")?.url.absoluteString, "https://s1.example.com")
        XCTAssertNil(SavedHub.from(typed: "  "))
    }
}

/// Plays a game and visits every settings call on a real hub in simulator mode. Skipped unless
/// HUB_ADDRESS is set (CI starts a hub and sets it; see appletv/BuzzardHost/README.md).
final class LiveHubTests: XCTestCase {
    func testHostAGameAndReadEverySetting() async throws {
        guard let a = ProcessInfo.processInfo.environment["HUB_ADDRESS"], let base = URL(string: a) else {
            throw XCTSkip("set HUB_ADDRESS to a simulator hub to run this")
        }
        let api = HubAPI(base: base)
        let sim = try await api.diagnostics().simulator
        try XCTSkipUnless(sim, "only against a simulator hub: this changes games and settings")
        func state() async throws -> HostState {
            try HostState.decode(try await URLSession.shared.data(from: base.appendingPathComponent("api/state")).0)
        }

        try await api.act(.load("family-starter"))
        try await api.act(.name("R", "Dad"))
        try await api.act(.join("R", true)); try await api.act(.join("G", true))
        try await api.act(.start)
        try await api.act(.select(0, 0))
        var s = try await state()
        if s.game.phase == .ddWager { try await api.act(.dailyDouble("R", 100)) } else {
            try await api.act(.open)
            try await api.press("R")
            s = try await state()
            XCTAssertEqual(s.game.winner, "R")
        }
        try await api.act(.correct)
        s = try await state()
        XCTAssertGreaterThan(s.game.player("R")?.score ?? 0, 0)
        var fix = try XCTUnwrap(ResultFix(s.game, category: 0, clue: 0))
        fix.set("R", false)
        try await api.act(fix.action)
        s = try await state()
        XCTAssertLessThan(s.game.player("R")?.score ?? 0, 0)
        try await api.act(.end)
        do { try await api.act(.end); XCTFail("nothing to end") }
        catch let e as HubError { guard case .refused = e else { return XCTFail("\(e)") } }

        try await api.act(.settings("volume", 35)); try await api.act(.catchUp("on", true))
        try await api.act(.birthday("Emma", "03-14")); try await api.act(.handicap("R", 50))
        s = try await state()
        XCTAssertEqual(s.game.settings.volume, 35); XCTAssertEqual(s.birthdays.map(\.day), [14])
        XCTAssertEqual(s.game.catchUp?.on, true); XCTAssertEqual(s.game.player("R")?.handicapMs, 50)
        try await api.act(.birthday("Emma", ""))

        let restart = try await api.power(.restart, duringGame: false)
        XCTAssertTrue(restart.contains("Simulator"))
        try await api.act(.start)
        do { _ = try await api.power(.shutdown, duringGame: false); XCTFail("a game is on") }
        catch let e as HubError { guard case .refused(let why) = e else { return XCTFail("\(e)") }; XCTAssertTrue(why.contains("game")) }
        let off = try await api.power(.shutdown, duringGame: true)
        XCTAssertTrue(off.contains("Simulator"))
        try await api.act(.end)

        let themes = try await api.themes(), voices = try await api.voices(), wifi = try await api.wifi(scan: true)
        XCTAssertFalse(themes.isEmpty); XCTAssertFalse(voices.isEmpty); XCTAssertFalse(wifi.nearby?.isEmpty ?? true)
        try await api.addWifi("Mom & Dad/5G", password: "longenough", join: false)
        let saved = try await api.wifi().saved.map(\.ssid)
        XCTAssertTrue(saved.contains("Mom & Dad/5G"))
        let left = try await api.agents()
        XCTAssertTrue(left.isEmpty)
        _ = try await api.cloud()

        let games = try await api.games(archived: true)
        let preview = try await api.game(games[0].id)
        XCTAssertFalse(preview.sections.isEmpty)
        _ = try await api.check(games[0].id)
        try await api.star("family-starter", true); try await api.star("family-starter", false)
        try await api.archive("family-starter", true); try await api.archive("family-starter", false)
        do { _ = try await api.importGame("nope", load: false); XCTFail("not JSON") } catch is HubError {}

        try await api.act(.age("Emma", .years(9)))
        let ages = try await api.ages(), form = try await api.makeForm()
        XCTAssertEqual(ages["Emma"], .years(9)); XCTAssertTrue(form.players.contains("Emma"))
        try await api.act(.age("Emma", nil))
        let broad = try await api.narrow("science"), fine = try await api.narrow("volcanoes")
        XCTAssertNotNil(broad); XCTAssertNil(fine)
        try await api.act(.settings("games_per_day", 3))
        s = try await state()
        XCTAssertEqual(s.game.settings.gamesPerDay, 3); XCTAssertEqual(s.maker?.phase, .idle)
        let ai = try await api.aiAccount()
        XCTAssertFalse(ai.connected); XCTAssertEqual(ai.provider, "chatgpt"); XCTAssertEqual(s.maker?.ai, "")
        do { try await api.useKey("nope"); XCTFail("not a key") } catch is HubError {}

        let key = try await api.onlyPairedPhones(true, name: "Test phone")
        let paired = HubAPI(base: base, key: key)
        let phones = try await paired.phones()
        XCTAssertTrue(phones.on); XCTAssertEqual(phones.phones.first { $0.id == phones.you }?.name, "Test phone")
        let pin = try await paired.pairingCode(), second = try await api.pair(code: pin, name: "Second")
        XCTAssertNotEqual(second, key)
        do { _ = try await api.pair(code: "x", name: "No"); XCTFail("wrong code") } catch is HubError {}
        let none = try await paired.onlyPairedPhones(false, name: "")
        XCTAssertNil(none)
        for p in try await paired.phones().phones { try await paired.removePhone(p.id) }

        let use = try await api.storage()
        XCTAssertGreaterThan(use.total, 0)
        let cal = try await api.calibrate(["gamma": .double(2.0)])
        XCTAssertEqual(cal.gamma, 2.0)
        _ = try await api.calibrate(["reset": true])
        try await api.testRing("rainbow"); try await api.showOnRing("#ff0000")
        try await api.tapCard("04:A2:2B:C1:5D:6E:80"); try await api.nameCard("04:A2:2B:C1:5D:6E:80", "Space")
        let d = try await api.diagnostics()
        XCTAssertEqual(d.nfc?.cards.first?.name, "Space"); XCTAssertFalse(d.presses.isEmpty)
        try await api.forgetCard("04:A2:2B:C1:5D:6E:80")
    }
}
