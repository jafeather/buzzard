import XCTest

/// Hosts a game in the app against a real hub in simulator mode, with players' presses sent the
/// way /diag sends them, then opens every settings page. Needs a hub, so it's skipped unless
/// HUB_ADDRESS is set (see ../README.md; CI does this on an iPhone and an iPad):
///   TEST_RUNNER_HUB_ADDRESS=http://localhost:8765 xcodebuild test -scheme BuzzardHost …
/// Screenshots go in the test report, and in SHOTS_DIR as files when that's set.
final class HostFlowTests: XCTestCase {
    private var hub = ""
    private let app = XCUIApplication()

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
        if try game()["started"] as? Bool == true { try act(["action": "end"]) }
        try act(["action": "age", "name": "Emma", "age": ""])      // from a test that failed halfway
        _ = try request("api/games/family-starter/archive", post: ["archived": false])
        app.launchArguments = ["-connect", hub]
    }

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
        XCTAssertTrue(play.waitForExistence(timeout: 10))
        scrollTo(play)
        shot("archived")
        play.tap()
        app.alerts.buttons["Play"].firstMatch.tap()
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 10))
        XCTAssertEqual(try game()["game_id"] as? String, "family-starter")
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
        key.tap(); key.typeText("nope")
        app.buttons["Connect the key"].tap()        // the hub turns it down without asking anyone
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
        for (page, expect) in [("game", "Time to buzz in"), ("ages", "No ages saved yet."), ("sound", "Volume"), ("look", "Theme"), ("ai", "No AI assistants connected yet."),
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
            shot("settings-\(page)")
            // An iPad keeps the list beside the page; an iPhone goes back to it.
            let back = app.navigationBars.buttons.matching(NSPredicate(format: "label == 'Settings' OR identifier == 'BackButton'")).firstMatch
            if !(row.exists && row.isHittable), back.exists { back.tap() }
        }
    }

    // MARK: helpers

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
        let s = XCUIScreen.main.screenshot(), device = UIDevice.current.userInterfaceIdiom == .pad ? "ipad" : "iphone"
        let a = XCTAttachment(screenshot: s)
        a.name = "\(device)-\(name)"
        a.lifetime = .keepAlways
        add(a)
        if let dir = ProcessInfo.processInfo.environment["SHOTS_DIR"], !dir.isEmpty {
            try? s.pngRepresentation.write(to: URL(fileURLWithPath: dir).appendingPathComponent("\(device)-\(name).png"))
        }
    }

    private func phase() throws -> String { try game()["phase"] as? String ?? "" }
    private func game() throws -> [String: Any] { try get("api/state")["game"] as? [String: Any] ?? [:] }

    private func waitForPhase(_ want: [String], timeout: TimeInterval = 10) throws {
        let end = Date().addingTimeInterval(timeout)
        while Date() < end {
            if want.contains(try phase()) { return }
            Thread.sleep(forTimeInterval: 0.2)
        }
        XCTFail("the hub is in \(try phase()), not \(want)")
    }

    private func press(_ button: String) throws { _ = try request("api/press/\(button)", post: [:]) }
    private func act(_ body: [String: Any]) throws { _ = try request("api/action", post: body) }
    private func get(_ path: String) throws -> [String: Any] {
        try JSONSerialization.jsonObject(with: request(path, post: nil)) as? [String: Any] ?? [:]
    }

    @discardableResult
    private func request(_ path: String, method: String = "GET", post: [String: Any]? = nil) throws -> Data {
        var r = URLRequest(url: try XCTUnwrap(URL(string: "\(hub)/\(path)")), timeoutInterval: 10)
        r.httpMethod = method
        if let post {
            r.httpMethod = "POST"
            r.httpBody = try JSONSerialization.data(withJSONObject: post)
            r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let done = expectation(description: path)
        var result: Result<Data, Error> = .success(Data())
        URLSession.shared.dataTask(with: r) { data, _, error in
            result = error.map { .failure($0) } ?? .success(data ?? Data())
            done.fulfill()
        }.resume()
        wait(for: [done], timeout: 15)
        return try result.get()
    }
}
