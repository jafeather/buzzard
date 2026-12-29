import XCTest

/// Hosts a game in the app against a real hub in simulator mode, with players' presses sent the
/// way /diag sends them, then opens every settings page. Needs a hub, so it's skipped unless
/// HUB_ADDRESS is set (see ../README.md; CI does this on an iPhone and an iPad):
///   TEST_RUNNER_HUB_ADDRESS=http://localhost:8765 xcodebuild test -scheme BuzzardHost …
/// Screenshots go in the test report, and in SHOTS_DIR as files when that's set.
final class HostFlowTests: XCTestCase {
    private var hub = ""
    private let app = XCUIApplication()
    /// This test's own key, while only paired phones can host. It outlives a test that failed halfway.
    private static var key: String?

    override func setUpWithError() throws {
        continueAfterFailure = false
        let env = ProcessInfo.processInfo.environment
        guard let a = env["HUB_ADDRESS"], !a.isEmpty else { throw XCTSkip("set TEST_RUNNER_HUB_ADDRESS to run this") }
        hub = a
        // A real iPhone first asks whether this test may use the local network. It only asks for an app
        // that's in front, so go there and wait for someone to tap Allow.
        if (try? get("api/state")) == nil, let me = Bundle.main.bundleIdentifier { XCUIApplication(bundleIdentifier: me).activate() }
        let end = Date().addingTimeInterval(120)
        while (try? get("api/state")) == nil, Date() < end { Thread.sleep(forTimeInterval: 2) }
        try XCTSkipUnless(try get("api/state")["sim"] as? Bool == true, "only against a simulator hub")
        _ = try request("api/phones/only", post: ["on": false])
        if try game()["started"] as? Bool == true { try act(["action": "end"]) }
        try act(["action": "age", "name": "Emma", "age": ""])      // from a test that failed halfway
        // No snow or fireworks: drawing them without a real GPU slows GitHub's Macs so much that taps and requests time out.
        try act(["action": "settings", "theme": "classic"])
        _ = try request("api/games/family-starter/archive", post: ["archived": false])
        app.launchArguments = ["-connect", hub, "-local", "test"]
    }

    override func tearDown() { XCUIDevice.shared.orientation = .portrait }

    func testHostABoardGame() throws {
        app.launch()
        connected()

        openTab("Games")
        let play = app.buttons["Play Family Starter"]
        scrollTo(play)
        shot("games")
        play.tap()
        app.alerts.buttons["Play"].firstMatch.tap()
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 10))
        try press("R"); try press("G")
        shot("title")
        let start = app.buttons["Start the game"], cell = app.buttons["cell-0-0"]
        start.tap()
        // The presses above move the button a little; a tap at that moment can miss, like a finger's.
        if !cell.waitForExistence(timeout: 5), start.exists { start.tap() }
        XCTAssertTrue(cell.waitForExistence(timeout: 10))
        shot("board")
        scrollTo(cell)
        cell.tap()
        try waitForPhase(["reading", "dd_wager"])
        if try phase() == "dd_wager" {              // the Daily Double's place is random
            let wager = app.textFields["Wager"]
            XCTAssertTrue(wager.waitForExistence(timeout: 5))
            wager.tap(); wager.typeText("200")
            app.buttons["Lock wager"].tap()
        } else {
            shot("reading")
            app.buttons["Open buzzing"].tap()
            try waitForPhase(["open"])
            try press("R")
        }
        try waitForPhase(["answering"])
        XCTAssertTrue(app.buttons["Correct"].isEnabled)
        shot("answering")
        app.buttons["Correct"].tap()
        try waitForPhase(["reveal"])
        shot("reveal")
        app.buttons["Back to board"].tap()
        try waitForPhase(["board"])

        scrollTo(cell)
        cell.tap()                                  // it's been played, so this fixes its result
        XCTAssertTrue(app.buttons["Save"].waitForExistence(timeout: 5))
        shot("fix")
        app.buttons["Save"].tap()
        XCTAssertTrue(app.buttons["Save"].waitForNonExistence(timeout: 5))

        app.buttons["End game"].firstMatch.tap()
        app.alerts.buttons["End game"].firstMatch.tap()
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 10))
    }

    func testPlayAnArchivedGame() throws {
        _ = try request("api/games/family-starter/archive", post: ["archived": true])
        app.launch()
        connected()
        openTab("Games")
        let note = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Goes to the archive'")).firstMatch
        XCTAssertTrue(note.waitForExistence(timeout: 10), "test_hub.py marks the quiz ladder as played")
        shot("played")
        let show = app.buttons["Show archived games"]
        scrollTo(show)
        show.tap()
        let play = app.buttons["Play Family Starter"]
        _ = play.waitForExistence(timeout: 3)
        scrollTo(play)
        XCTAssertTrue(play.exists)
        shot("archived")
        play.tap()
        app.alerts.buttons["Play"].firstMatch.tap()
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 10))
        XCTAssertEqual(try game()["game_id"] as? String, "family-starter")
    }

    /// Two games are cut off (another one is put on, which the hub treats like a crash): one goes on, one is thrown away.
    func testResumeAnUnfinishedGame() throws {
        for u in try unfinished() { try act(["action": "forget_unfinished", "play_id": u["play_id"] as? String ?? ""]) }
        let quizzes = [["Cut Off Night", 700], ["Forgotten Night", 100]] as [[Any]]
        for q in quizzes {
            let game: [String: Any] = ["title": q[0], "daily_doubles": 0, "categories": [["name": "Space", "clues": [
                ["value": 200, "clue": "The planet we live on", "response": "What is Earth?"],
                ["value": 400, "clue": "The closest star to us", "response": "What is the Sun?"]]]]]
            _ = try request("api/games", post: ["game": game, "load": true])
            try act(["action": "start"])
            try act(["action": "select", "category": 0, "clue": 0])
            try act(["action": "reveal"]); try act(["action": "board"])
            try act(["action": "adjust", "player": "red", "delta": q[1]])
        }
        try act(["action": "load", "game_id": "family-starter"])
        XCTAssertEqual(try unfinished().count, 2)

        app.launch()
        connected()
        let away = app.buttons["Throw away Forgotten Night"]
        XCTAssertTrue(away.waitForExistence(timeout: 10))
        shot("unfinished")
        scrollTo(away)
        away.tap()
        app.alerts.buttons["Throw away"].firstMatch.tap()
        XCTAssertTrue(away.waitForNonExistence(timeout: 10))
        let resume = app.buttons["Resume Cut Off Night"]
        scrollTo(resume)
        resume.tap()
        XCTAssertTrue(app.buttons["End game"].firstMatch.waitForExistence(timeout: 10))
        XCTAssertFalse(resume.exists)
        shot("resumed")
        let g = try game(), clues = (g["categories"] as? [[String: Any]])?.first?["clues"] as? [[String: Any]]
        XCTAssertEqual(g["title"] as? String, "Cut Off Night")
        XCTAssertEqual((g["players"] as? [[String: Any]])?.first?["score"] as? Int, 700)
        XCTAssertEqual(clues?.map { $0["used"] as? Bool }, [true, false])
        XCTAssertEqual(try unfinished().count, 0)
        try act(["action": "end"])
        try act(["action": "load", "game_id": "family-starter"])
    }

    /// Puts one together in the Games tab. Which boards it starts with is tested in BuzzardKit.
    func testMakeAMultiRoundGame() throws {
        app.launch()
        connected()
        openTab("Games")
        tap("New multi-round game")
        let name = app.textFields["match-title"]
        XCTAssertTrue(name.waitForExistence(timeout: 10))
        let title = "Test Match \(Int.random(in: 1000...9999))"
        name.tap(); name.typeText(title + "\n")
        app.segmentedControls.buttons["2"].tap()
        shot("match-new")
        let save = app.buttons["Save"]
        scrollTo(save)
        save.tap()
        let play = app.buttons["Play \(title)"]
        _ = play.waitForExistence(timeout: 10)
        scrollTo(play)
        XCTAssertTrue(play.exists)
        shot("match-in-games")
        let made = try XCTUnwrap((try get("api/state")["games"] as? [[String: Any]])?.first { $0["title"] as? String == title })
        XCTAssertEqual((made["rounds"] as? [[String: Any]])?.count, 2)
    }

    /// Three rounds of one clue each: two hosted from here, with the phone handed over, and one played on this screen.
    func testPlayAMultiRoundGame() throws {
        let boards = try ["One", "Two", "Three"].map { n -> String in
            let game: [String: Any] = ["title": "Match Board \(n)", "daily_doubles": 0, "categories": [["name": "Space", "clues": [
                ["value": 200, "clue": "The planet we live on", "response": "What is Earth?"]]]]]
            let made = try JSONSerialization.jsonObject(with: request("api/games", post: ["game": game])) as? [String: Any]
            return try XCTUnwrap(made?["game_id"] as? String)
        }
        for p in ["R", "G", "B", "Y"] { try act(["action": "leave", "player": p]) }
        let match: [String: Any] = ["game_type": "match", "title": "Test Match Night", "rounds": [
            ["game_id": boards[0], "host": "red"], ["game_id": boards[1], "host": "green"], ["game_id": boards[2], "host": "none"]]]
        _ = try request("api/games", post: ["game": match, "load": true])
        let green = try XCTUnwrap((try game()["players"] as? [[String: Any]])?[1]["name"] as? String)
        app.launch()
        connected()
        XCTAssertEqual(try hosting(), "R")
        tap("round-host"); tap(green)                           // green instead: the two swap
        let end = Date().addingTimeInterval(10)
        while try hosting() != "G", Date() < end { Thread.sleep(forTimeInterval: 0.2) }
        XCTAssertEqual(try hosting(), "G")
        shot("match-title")

        tap("Start the game")
        scrollTo(app.buttons["cell-0-0"]); tap("cell-0-0")
        tap("Open buzzing")
        try waitForPhase(["open"])
        try press("R")
        tap("Correct"); tap("Back to board")
        try waitForPhase(["done"])
        XCTAssertTrue(app.buttons["next-round"].waitForExistence(timeout: 10))
        shot("match-round-over")

        tap("next-round")
        XCTAssertTrue(app.buttons["hand-over"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["Start the game"].exists)     // covered until red has the phone
        XCTAssertEqual(try hosting(), "R")
        shot("match-hand-over")
        tap("hand-over")

        let show = app.buttons["Show the game here"].firstMatch
        _ = show.waitForExistence(timeout: 10)
        scrollTo(show)
        show.tap()
        XCUIDevice.shared.orientation = .landscapeLeft
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 10))
        shot("couch-match-title")
        tap("Start the game")
        tap("board-0-0"); tap("Open buzzing")
        try waitForPhase(["open"])
        try press("B")
        tap("Check the answer"); tap("Got it"); tap("Back to the board")
        XCTAssertTrue(app.buttons["next-round"].waitForExistence(timeout: 10))
        shot("couch-match-round-over")
        tap("next-round")
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 10))
        let m = try XCTUnwrap(try game()["match"] as? [String: Any])
        XCTAssertEqual(m["round"] as? Int, 3)
        XCTAssertEqual((try game()["players"] as? [[String: Any]])?.map { $0["score"] as? Int }, [200, 0, 200, 0])
        shot("couch-match-last-title")
        try act(["action": "load", "game_id": "family-starter"])
    }

    func testHostAQuizLadder() throws {
        try act(["action": "load", "game_id": "family-quiz-ladder"])
        try press("G")
        app.launch()
        connected()
        app.buttons["Start the game"].tap()
        try waitForPhase(["choosing"], timeout: 60)     // the answers appear one by one
        try act(["action": "answer", "choice": "B"])
        let lock = app.buttons["Lock in B"]
        XCTAssertTrue(lock.waitForExistence(timeout: 5))
        shot("ladder")
        lock.tap()
        try waitForPhase(["result", "done"], timeout: 30)
        let right = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Right answer:'")).firstMatch
        XCTAssertTrue(right.waitForExistence(timeout: 10))      // the app shows it a moment after the hub
        shot("ladder-result")
    }

    /// A whole game with no TV and nobody hosting: everything's tapped here, except the buzzing.
    func testPlayOnThisDevice() throws {
        let game: [String: Any] = ["title": "Couch Night", "daily_doubles": 0, "categories": [
            ["name": "Space", "clues": [["value": 200, "clue": "The planet we live on", "response": "What is Earth?"],
                                        ["value": 400, "clue": "The closest star to us", "response": "What is the Sun?", "daily_double": true]]],
            ["name": "Animals", "clues": [["value": 200, "clue": "The largest land animal", "response": "What is the elephant?"]]]],
            "final": ["category": "Oceans", "clue": "The largest one on Earth", "response": "What is the Pacific?"]]
        _ = try request("api/games", post: ["game": game, "load": true])
        try openCouch()
        tap("seat-R"); tap("seat-G")
        let red = try XCTUnwrap((try self.game()["players"] as? [[String: Any]])?.first?["name"] as? String)
        XCTAssertTrue(app.buttons["\(red), in"].waitForExistence(timeout: 5))
        shot("couch-title")
        tap("Start the game")

        // Red gets one right …
        tap("board-0-0")
        try waitForPhase(["reading"])
        shot("couch-reading")
        tap("Open buzzing")
        try waitForPhase(["open"])
        try press("R")
        let answer = app.staticTexts["What is Earth?"]
        XCTAssertTrue(app.buttons["Check the answer"].waitForExistence(timeout: 5))
        XCTAssertFalse(answer.exists)
        shot("couch-answering")
        tap("Check the answer")
        XCTAssertTrue(answer.waitForExistence(timeout: 5))
        shot("couch-check")
        tap("Got it")
        try waitForPhase(["reveal"])
        tap("Back to the board")
        shot("couch-board")

        // … risks 100 on the Daily Double and gets it …
        tap("board-0-1")
        try waitForPhase(["dd_wager"])
        tap("Half"); tap("Less")
        shot("couch-daily-double")
        tap("Lock it in")
        tap("Check the answer"); tap("Got it"); tap("Back to the board")

        // … and green misses one. Everybody saw the answer, so that ends the clue.
        tap("board-1-0"); tap("Open buzzing")
        try waitForPhase(["open"])
        try press("G")
        tap("Check the answer"); tap("Missed it")
        try waitForPhase(["reveal"])
        tap("Back to the board")

        try waitForPhase(["final_wager"])
        let players = try XCTUnwrap(try self.game()["players"] as? [[String: Any]])
        XCTAssertEqual(players.map { $0["score"] as? Int }, [300, -200, 0, 0])
        shot("couch-final")
        tap(red); tap("All in"); tap("Lock it in")
        tap("Show the final clue")
        tap("Start the timer")
        XCTAssertTrue(app.staticTexts["final-seconds"].waitForExistence(timeout: 5))
        shot("couch-final-timer")
        tap("Show the answer")
        shot("couch-final-answer")
        // Not in the middle: on the 13-inch iPad simulator (iPadOS 26.5) this button ignores a tap at exactly
        // its center, and takes one 6 points beside it. A real iPad takes both.
        let right = app.buttons["\(red) is right"].firstMatch
        XCTAssertTrue(right.waitForExistence(timeout: 30))
        right.coordinate(withNormalizedOffset: CGVector(dx: 0.3, dy: 0.3)).tap()
        try waitForPhase(["done"])
        XCTAssertTrue(app.buttons["Play it again"].waitForExistence(timeout: 5))
        shot("couch-done")
        tap("Choose another game")
        XCTAssertTrue(app.buttons["Make a new game"].waitForExistence(timeout: 5))
        try act(["action": "load", "game_id": "family-starter"])
    }

    /// The fullest screens: six categories, four players, a long clue. An iPad also upright.
    func testAFullBoardOnThisDevice() throws {
        let long = "Built over about two hundred years, this very long wall in the north of a country in Asia was meant to keep raiders on horses out"
        let names = ["World Landmarks", "Animals of the Sea", "Books for Children", "Around the Kitchen", "Outer Space", "Winter Holidays"]
        let categories = names.enumerated().map { i, name in
            ["name": name, "clues": (1...5).map { ["value": $0 * 200, "clue": i == 0 && $0 == 1 ? long : "Clue number \($0) about topic \(i)",
                                                   "response": "What is thing \(i * 5 + $0)?"] as [String: Any] }] as [String: Any]
        }
        _ = try request("api/games", post: ["game": ["title": "Full House Night", "daily_doubles": 0, "categories": categories] as [String: Any], "load": true])
        try openCouch()
        tap("Start the game")
        XCTAssertTrue(app.buttons["board-5-4"].waitForExistence(timeout: 10))
        shot("couch-full-board")
        let pad = UIDevice.current.userInterfaceIdiom == .pad
        if pad { XCUIDevice.shared.orientation = .portrait; shot("couch-upright-board") }
        tap("board-0-0")
        tap("Open buzzing")
        try waitForPhase(["open"])
        try press("Y")
        XCTAssertTrue(app.buttons["Check the answer"].waitForExistence(timeout: 5))
        if pad { shot("couch-upright-clue"); XCUIDevice.shared.orientation = .landscapeLeft }
        tap("Check the answer")
        shot("couch-full-clue")
        tap("Got it")
        try waitForPhase(["reveal"])
        tap("Back to the host screen")
        try act(["action": "end"])
        try act(["action": "load", "game_id": "family-starter"])
    }

    func testPlayAQuizLadderOnThisDevice() throws {
        try act(["action": "load", "game_id": "family-quiz-ladder"])
        try openCouch()
        tap("seat-G")
        tap("Start the game")
        try waitForPhase(["choosing"], timeout: 60)
        tap("lifeline-A")
        app.alerts.buttons["Use it"].firstMatch.tap()
        let left = try waitForFifty()
        tap("answer-\(left)")
        XCTAssertTrue(app.buttons["Lock in \(left)"].waitForExistence(timeout: 5))
        shot("couch-ladder")
        tap("Lock in \(left)")
        try waitForPhase(["result"], timeout: 30)
        shot("couch-ladder-result")
        tap("Back to the host screen")
        XCTAssertTrue(app.buttons["End game"].firstMatch.waitForExistence(timeout: 5))
        try act(["action": "end"])
        try act(["action": "load", "game_id": "family-starter"])
    }

    /// Two climbs without leaving the game's screen, starting from a board game: one walks away, one gets to the top.
    func testClimbAWholeQuizLadderOnThisDevice() throws {
        let questions: [[String: Any]] = (1...10).flatMap { n in ["one", "two", "three"].map { which in
            ["level": n, "question": "Test question \(which) of level \(n)?", "correct": "Yes \(n)", "wrong": ["No \(n)", "Never \(n)", "Nope \(n)"]] } }
        _ = try request("api/games", post: ["game": ["game_type": "ladder", "title": "Couch Climb", "levels": 10, "questions": questions] as [String: Any]])
        try act(["action": "load", "game_id": "family-starter"])
        try openCouch()
        tap("Choose a game")
        let play = app.buttons["Play Couch Climb"].firstMatch
        _ = play.waitForExistence(timeout: 10)      // it's near the top: don't scroll past it while the list loads
        scrollTo(play)
        play.tap()
        app.alerts.buttons["Play"].firstMatch.tap()

        tap("seat-R")                               // straight back on the players' screen
        shot("couch-climb-title")
        tap("Start the game")
        try waitForPhase(["choosing"], timeout: 30)
        for (id, name) in [("A", "fifty_fifty"), ("C", "swap"), ("B", "ask_family")] {
            tap("lifeline-\(id)")
            app.alerts.buttons["Use it"].firstMatch.tap()
            let end = Date().addingTimeInterval(10)
            while (try ladder()["lifelines"] as? [String: Bool])?[name] != false, Date() < end { Thread.sleep(forTimeInterval: 0.2) }
            XCTAssertEqual((try ladder()["lifelines"] as? [String: Bool])?[name], false, name)
            try waitForPhase(["choosing"], timeout: 30)     // a new question's answers appear one by one
        }
        shot("couch-climb-family")
        try answerRight()
        tap("Next question")
        try waitForPhase(["choosing"], timeout: 30)
        tap("Walk away: $100")
        app.alerts.buttons["Walk away"].firstMatch.tap()
        try waitForPhase(["result"])
        shot("couch-climb-walked")
        tap("Finish")
        try waitForPhase(["done"])
        XCTAssertEqual(try ladder()["take_home"] as? Int, 100)

        tap("Play it again")
        tap("seat-G")
        tap("Start the game")
        for level in 1...10 {
            try waitForPhase(["choosing"], timeout: 30)
            XCTAssertEqual(try ladder()["level"] as? Int, level)
            try answerRight()
            if level == 10 { shot("couch-climb-top") }
            tap(level < 10 ? "Next question" : "Finish")
        }
        try waitForPhase(["done"])
        XCTAssertEqual(try ladder()["take_home"] as? Int, 1_000_000)
        shot("couch-climb-done")
        try act(["action": "load", "game_id": "family-starter"])
    }

    private var device: String { UIDevice.current.userInterfaceIdiom == .pad ? "iPad" : "iPhone" }

    /// The startup intro (left out of the other tests) ends by itself and then lets taps through.
    func testIntroGivesWayToTheApp() throws {
        app.launchArguments = ["-local", "test", "-fresh", "YES", "-mode", "ask", "-intro", "YES"]
        app.launch()
        shot("intro")                               // whatever a slow simulator has got to
        let first = app.buttons["Buzzer game"]
        XCTAssertTrue(first.waitForExistence(timeout: 90))
        XCTAssertTrue(app.buttons["Skip the intro"].waitForNonExistence(timeout: 10))
        first.tap()
        XCTAssertTrue(first.waitForNonExistence(timeout: 10))
    }

    /// The first screen, then a quiz ladder with no hub at all: a name, a lifeline, answers until one is
    /// wrong, and the result is still there after a restart.
    func testPlayWithoutAHub() throws {
        app.launchArguments = ["-local", "test", "-fresh", "YES", "-mode", "ask"]
        app.launch()
        XCTAssertTrue(app.buttons["Buzzer game"].waitForExistence(timeout: 90))
        shot("mode")
        tap("\(device) only")
        let name = app.textFields["name-G"], play = app.buttons["Play Family Quiz Ladder"]
        XCTAssertTrue(play.waitForExistence(timeout: 10))
        shot("alone-home")
        scrollTo(name)
        name.tap()
        name.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: 12) + "Emma\n")
        for _ in 0..<4 where !play.isHittable { app.swipeDown() }
        play.tap()
        XCUIDevice.shared.orientation = .landscapeLeft
        tap("seat-G")
        XCTAssertTrue(app.buttons["Emma, in"].waitForExistence(timeout: 5))
        shot("alone-title")
        tap("Start the game")
        let walk = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Walk away'")).firstMatch
        XCTAssertTrue(walk.waitForExistence(timeout: 90))       // the question and four answers are read first
        // This device's own voice made its files: without one, asking for it again is refused.
        let refused = app.alerts["That didn't work"], voiced = Date().addingTimeInterval(20)
        tap("Read it again")
        while refused.waitForExistence(timeout: 2) {
            refused.buttons["OK"].tap()
            guard Date() < voiced else { XCTFail("the question has no voice"); break }
            tap("Read it again")
        }
        tap("lifeline-B")
        app.alerts.buttons["Use it"].firstMatch.tap()
        let next = app.buttons["Next question"].firstMatch, finish = app.buttons["Finish"].firstMatch
        for question in 1...15 {
            XCTAssertTrue(walk.waitForExistence(timeout: 90))
            tap("answer-A")
            if question == 1 { shot("alone-ladder") }
            tap("Lock in A")
            let end = Date().addingTimeInterval(30)
            while !next.exists, !finish.exists, Date() < end { Thread.sleep(forTimeInterval: 0.2) }
            if question == 1 { shot("alone-result") }
            if finish.exists { break }
            next.tap()
        }
        tap("Finish")
        XCTAssertTrue(app.buttons["Play it again"].waitForExistence(timeout: 10))
        shot("alone-done")

        app.terminate()
        XCUIDevice.shared.orientation = .portrait
        app.launchArguments = ["-local", "test", "-mode", "alone"]
        app.launch()
        XCTAssertTrue(play.waitForExistence(timeout: 90))
        let row = app.staticTexts["Emma"].firstMatch            // on the all-time table; the name field isn't a text
        scrollTo(row)
        XCTAssertTrue(row.exists)
        shot("alone-table")
        let buzzers = app.buttons["Buzzer game"].firstMatch
        scrollTo(buzzers)
        XCTAssertTrue(buzzers.isHittable)
    }

    /// A board game with no hub: touching a pad is buzzing in. iPhones are too small for it.
    func testBuzzPadsWithoutAHub() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad, "board games need an iPad's screen")
        app.launchArguments = ["-local", "test", "-fresh", "YES", "-mode", "alone"]
        app.launch()
        let play = app.buttons["Play Family Starter"]
        XCTAssertTrue(play.waitForExistence(timeout: 90))
        play.tap()
        XCUIDevice.shared.orientation = .landscapeLeft
        tap("seat-R"); tap("seat-G"); tap("seat-B"); tap("seat-Y")
        tap("Start the game")
        shot("pads-board")
        let red = app.buttons["Red's buzz pad"].firstMatch, lit = app.buttons["Green's buzz pad, lit"].firstMatch
        XCTAssertTrue(red.waitForExistence(timeout: 10))
        // GitHub's simulators can freeze for longer than the 5 seconds the pads stay lit. The test then goes on with
        // the next clue. These are in the top row, which never has the Daily Double; the longest ones come first.
        var clues = ["board-3-0", "board-2-0", "board-1-0", "board-5-0", "board-4-0"]
        let check = app.buttons["Check the answer"].firstMatch, timeUp = app.buttons["Show the answer"].firstMatch
        /// Opens clues until the pads are seen lit.
        func light(touchEarly: Bool = false) {
            while !clues.isEmpty {
                tap(clues.removeFirst())
                if touchEarly {
                    app.buttons["pad-R"].firstMatch.tap()       // while the clue is read: too early, and that's all it does
                    shot("pads-reading")
                }
                let end = Date().addingTimeInterval(60)
                while !lit.exists, !check.exists, !timeUp.exists, Date() < end { Thread.sleep(forTimeInterval: 0.2) }
                if lit.exists { return }
                XCTContext.runActivity(named: "Too slow to see the pads lit") { _ in
                    if check.exists { tap("Check the answer"); tap("Missed it") } else { tap("Show the answer") }
                    tap("Back to the board")
                }
            }
            XCTFail("never saw the pads lit in:\n\(app.debugDescription)")
        }

        light(touchEarly: true)
        shot("pads-lit")
        tap("Show the answer")                      // nobody buzzes in, so the time runs out
        tap("Back to the board")

        light()
        app.buttons["pad-G"].firstMatch.tap()
        while !check.waitForExistence(timeout: 5), timeUp.exists {
            tap("Show the answer"); tap("Back to the board")
            light()
            app.buttons["pad-G"].firstMatch.tap()
        }
        tap("Check the answer")
        shot("pads-check")
        tap("Missed it")
        tap("Back to the board")
        XCTAssertTrue(app.buttons["board-0-0"].waitForExistence(timeout: 10))
        XCUIDevice.shared.orientation = .portrait
        shot("pads-upright")
        XCUIDevice.shared.orientation = .landscapeLeft
        tap("Back to your games")
        app.alerts.buttons["Stop the game"].firstMatch.tap()
        XCTAssertTrue(play.waitForExistence(timeout: 10))
    }

    /// Copies a game from the hub, changes it there, copies it again, and finds it in the iPad-only list.
    func testKeepAGameOnThisDevice() throws {
        func save(_ first: String) throws {
            let questions: [[String: Any]] = (1...10).flatMap { n in ["one", "two"].map { which in
                ["level": n, "question": "\(first) \(which) of level \(n)?", "correct": "Yes \(n)", "wrong": ["No \(n)", "Never \(n)", "Nope \(n)"]] } }
            _ = try request("api/test/game", post: ["game": ["id": "trip-ladder", "game_type": "ladder", "title": "Trip Ladder", "levels": 10,
                                                         "questions": questions] as [String: Any]])
        }
        try save("Test question")
        _ = try request("api/games/trip-ladder/archive", post: ["archived": false])      // where an earlier run left it
        app.launchArguments += ["-fresh", "YES"]
        app.launch()
        connected()
        openTab("Games")
        let keep = app.buttons["Keep Trip Ladder on this \(device)"], kept = app.staticTexts["On this \(device), also without the hub"].firstMatch
        _ = keep.waitForExistence(timeout: 3)       // the list only has the rows that are on screen
        scrollTo(keep)
        XCTAssertTrue(keep.exists)
        shot("keep")
        keep.tap()
        XCTAssertTrue(kept.waitForExistence(timeout: 30))
        shot("kept")
        try save("New question")                    // the list looks again when it's opened
        openTab("Play"); openTab("Games")
        let update = app.buttons["Update the copy of Trip Ladder on this \(device)"]
        _ = update.waitForExistence(timeout: 5)
        scrollTo(update)
        XCTAssertTrue(update.waitForExistence(timeout: 10))
        update.tap()
        XCTAssertTrue(kept.waitForExistence(timeout: 30))

        app.terminate()
        app.launchArguments = ["-local", "test", "-mode", "alone"]
        app.launch()
        XCTAssertTrue(app.buttons["Play Trip Ladder"].waitForExistence(timeout: 90))
        shot("alone-kept")
        _ = try request("api/games/trip-ladder/archive", post: ["archived": true])
    }

    /// Signs in and makes a game with the stand-in for ChatGPT in test_hub.py.
    func testMakeANewGame() throws {
        _ = try request("api/ai", method: "DELETE")
        _ = try request("api/make/cancel", post: [:])
        try act(["action": "age", "name": "Emma", "age": 9])
        app.launch()
        connected()
        openTab("Games")
        app.buttons["Make a new game"].tap()

        let signIn = app.buttons["Continue with ChatGPT"]
        XCTAssertTrue(signIn.waitForExistence(timeout: 10))
        shot("make-sign-in")
        let key = app.secureTextFields["API key"]
        key.tap(); key.typeText("nope\n")          // Go; the hub turns it down without asking anyone
        let no = app.staticTexts.matching(NSPredicate(format: "label CONTAINS 'a Claude or OpenAI API key. Copy'")).firstMatch
        XCTAssertTrue(no.waitForExistence(timeout: 10))
        for _ in 0..<4 where !signIn.isHittable { app.swipeDown() }
        signIn.tap()                                // the browser opens, is sent back at once, and closes by itself

        let emma = app.switches["Emma"].firstMatch
        XCTAssertTrue(emma.waitForExistence(timeout: 30), "not signed in:\n\(app.debugDescription)")
        emma.tap()
        app.buttons["Quick board"].tap()
        shot("make-form")
        let suggest = app.buttons["Suggest categories"]
        scrollTo(suggest)
        suggest.tap()

        let write = app.buttons["Make the game"]
        XCTAssertTrue(write.waitForExistence(timeout: 20))
        let first = app.textFields["Category 1"]
        let before = first.value as? String
        app.buttons["Swap category 1"].tap()
        XCTAssertNotEqual(first.value as? String, before)
        shot("make-categories")
        scrollTo(write)
        write.tap()
        XCTAssertTrue(app.buttons["Cancel"].waitForExistence(timeout: 5))
        shot("make-working")

        let play = app.buttons["Play now"]
        XCTAssertTrue(play.waitForExistence(timeout: 40))
        let replace = app.buttons["Replace this one"].firstMatch
        scrollTo(replace)
        shot("make-done")
        replace.tap()
        XCTAssertTrue(play.waitForNonExistence(timeout: 5))
        XCTAssertTrue(play.waitForExistence(timeout: 20), "no new question:\n\(app.debugDescription)")
        play.tap()
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 10))
        XCTAssertEqual(try game()["title"] as? String, "Test Night")
        XCTAssertFalse(app.buttons["Play now"].exists)
        try act(["action": "load", "game_id": "family-starter"])
    }

    func testEverySettingsPage() throws {
        app.launch()
        connected()
        openTab("Settings")
        // For the pages that load something from the hub, wait for that and not for a fixed label.
        for (page, expect) in [("game", "Time to buzz in"), ("ages", "No ages saved yet."), ("sound", "Volume"), ("look", "Theme"), ("phones", "Only paired phones"), ("ai", "No AI assistants connected yet."),
                               ("wifi", "On Home WiFi"), ("diagnostics", "Buttons"), ("feedback", "Send"), ("hub", "Choose another hub")] {
            // Its icon has the same id, but can't be tapped.
            let row = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == %@ AND elementType IN %@", "settings-\(page)",
                [XCUIElement.ElementType.button.rawValue, XCUIElement.ElementType.staticText.rawValue])).firstMatch
            XCTAssertTrue(row.waitForExistence(timeout: 5), page)
            if page == "game" { shot("settings") }
            row.tap()
            let there = app.descendants(matching: .any).matching(NSPredicate(format: "label ==[c] %@ OR label BEGINSWITH[c] %@", expect, expect)).firstMatch
            XCTAssertTrue(there.waitForExistence(timeout: 10), "\(page): no \"\(expect)\" in:\n\(app.debugDescription)")
            Thread.sleep(forTimeInterval: 1)            // lists fill in from the hub
            if page == "hub" {                          // a hub in simulator mode only says what it would do
                let restart = app.buttons["Restart the hub"]
                scrollTo(restart)
                restart.tap()
                app.alerts.buttons["Restart"].firstMatch.tap()
                XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Simulator: a real hub would restart'")).firstMatch.waitForExistence(timeout: 10))
            }
            shot("settings-\(page)")
            // An iPad keeps the list beside the page; an iPhone goes back to it.
            let back = app.navigationBars.buttons.matching(NSPredicate(format: "label == 'Settings' OR identifier == 'BackButton'")).firstMatch
            if !(row.exists && row.isHittable), back.exists { back.tap() }
        }
    }

    /// Only paired phones can host: the app asks for the TV's code (test_hub.py's is 123456), then works.
    func testPairWithTheCodeOnTheTV() throws {
        let made = try JSONSerialization.jsonObject(with: request("api/phones/only", post: ["on": true, "app": true, "name": "Test"]))
        Self.key = try XCTUnwrap((made as? [String: Any])?["key"] as? String)
        app.launch()
        let code = app.textFields["Code from the TV"]
        XCTAssertTrue(code.waitForExistence(timeout: 90), "no pairing screen in:\n\(app.debugDescription)")
        shot("pair")
        code.tap(); code.typeText("111111")                    // the sixth digit sends it
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'wrong code'")).firstMatch.waitForExistence(timeout: 15))
        shot("pair-wrong")
        code.tap(); code.typeText("123456")
        connected()
        openTab("Settings")
        let row = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'settings-phones' AND elementType IN %@",
            [XCUIElement.ElementType.button.rawValue, XCUIElement.ElementType.staticText.rawValue])).firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: 5))
        row.tap()
        XCTAssertTrue(app.staticTexts["This one"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.staticTexts["123456"].exists || app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS '123456' OR value CONTAINS '123456'")).firstMatch.exists)
        shot("settings-phones-paired")
        _ = try request("api/phones/only", post: ["on": false])
    }

    // MARK: helpers

    /// Starts the app and turns it into the game's screen. Sideways, or an iPhone is too narrow.
    private func openCouch() throws {
        for p in ["R", "G", "B", "Y"] { try act(["action": "leave", "player": p]) }      // whoever's in from an earlier test
        app.launch()
        connected()
        let play = app.buttons["Show the game here"].firstMatch
        scrollTo(play)
        play.tap()
        XCUIDevice.shared.orientation = .landscapeLeft
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 10))
    }

    /// Taps a button by its label or id, once it's there.
    private func tap(_ name: String, line: UInt = #line) {
        let b = app.buttons[name].firstMatch
        XCTAssertTrue(b.waitForExistence(timeout: 30), "no \(name) in:\n\(app.debugDescription)", line: line)
        let end = Date().addingTimeInterval(5)
        while !(b.isHittable && b.isEnabled), Date() < end { Thread.sleep(forTimeInterval: 0.1) }
        b.tap()
    }

    private func ladder() throws -> [String: Any] { try game()["ladder"] as? [String: Any] ?? [:] }

    /// Taps the right answer (the hub knows it) and locks it in.
    private func answerRight() throws {
        let right = try XCTUnwrap(try ladder()["correct"] as? String)
        tap("answer-\(right)")
        tap("Lock in \(right)")
        try waitForPhase(["result"], timeout: 30)
        XCTAssertEqual(try ladder()["outcome"] as? String, "right")
    }

    /// Two answers are gone: the letter of one that's left.
    private func waitForFifty() throws -> String {
        let end = Date().addingTimeInterval(10)
        while Date() < end {
            let choices = (try game()["ladder"] as? [String: Any])?["choices"] as? [[String: Any]] ?? []
            let left = choices.filter { $0["gone"] as? Bool == false }.compactMap { $0["id"] as? String }
            if left.count == 2 { return left[0] }
            Thread.sleep(forTimeInterval: 0.2)
        }
        XCTFail("50:50 didn't take two answers away")
        return ""
    }

    private func openTab(_ name: String) {
        let bar = app.tabBars.buttons[name].firstMatch
        (bar.waitForExistence(timeout: 2) ? bar : app.buttons[name].firstMatch).tap()
    }

    /// GitHub's Macs can take most of a minute after a launch.
    private func connected() {
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 90), "never connected to \(hub):\n\(app.debugDescription)")
    }

    private func scrollTo(_ e: XCUIElement) {
        for _ in 0..<8 where !(e.exists && e.isHittable) { app.swipeUp() }
    }

    private func shot(_ name: String) {
        Thread.sleep(forTimeInterval: 0.6)          // screens cross-fade
        let s = XCUIScreen.main.screenshot(), device = UIDevice.current.userInterfaceIdiom == .pad ? "ipad" : "iphone"
        let a = XCTAttachment(screenshot: s)
        a.name = "\(device)-\(name)"
        a.lifetime = .keepAlways
        add(a)
        if let dir = ProcessInfo.processInfo.environment["SHOTS_DIR"], !dir.isEmpty {
            try? s.pngRepresentation.write(to: URL(fileURLWithPath: dir).appendingPathComponent("\(device)-\(name).png"))
        }
    }

    /// Who hosts this round of a multi-round game.
    private func hosting() throws -> String? {
        ((try game()["match"] as? [String: Any])?["host"] as? [String: Any])?["player"] as? String
    }

    private func unfinished() throws -> [[String: Any]] { try get("api/state")["unfinished"] as? [[String: Any]] ?? [] }
    private func phase() throws -> String { try game()["phase"] as? String ?? "" }
    private func game() throws -> [String: Any] { try get("api/state")["game"] as? [String: Any] ?? [:] }

    private func waitForPhase(_ want: [String], timeout: TimeInterval = 10) throws {
        let end = Date().addingTimeInterval(timeout)
        while Date() < end {
            if want.contains(try phase()) { return }
            Thread.sleep(forTimeInterval: 0.2)
        }
        shot("stuck")
        XCTFail("the hub is in \(try phase()), not \(want). Alerts: \(app.alerts.allElementsBoundByIndex.map(\.label)). On screen:\n\(app.debugDescription)")
    }

    private func press(_ button: String) throws { _ = try request("api/press/\(button)", post: [:]) }
    private func act(_ body: [String: Any]) throws { _ = try request("api/action", post: body) }
    private func get(_ path: String) throws -> [String: Any] {
        try JSONSerialization.jsonObject(with: request(path, post: nil)) as? [String: Any] ?? [:]
    }

    @discardableResult
    private func request(_ path: String, method: String = "GET", post: [String: Any]? = nil) throws -> Data {
        var r = URLRequest(url: try XCTUnwrap(URL(string: "\(hub)/\(path)")), timeoutInterval: 30)
        r.httpMethod = method
        if let post {
            r.httpMethod = "POST"
            r.httpBody = try JSONSerialization.data(withJSONObject: post)
            r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        if let key = Self.key { r.setValue("Bearer \(key)", forHTTPHeaderField: "Authorization") }
        let done = expectation(description: path)
        var result: Result<Data, Error> = .success(Data())
        URLSession.shared.dataTask(with: r) { data, _, error in
            result = error.map { .failure($0) } ?? .success(data ?? Data())
            done.fulfill()
        }.resume()
        wait(for: [done], timeout: 35)
        return try result.get()
    }
}
