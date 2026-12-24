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
        try XCTSkipUnless(try get("api/state")["sim"] as? Bool == true, "only against a simulator hub")
        if try game()["started"] as? Bool == true { try act(["action": "end"]) }
        app.launchArguments = ["-connect", hub]
    }

    func testHostABoardGame() throws {
        app.launch()
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 30), "never connected to \(hub)")

        openTab("Games")
        let play = app.buttons["Play Family Starter"]
        scrollTo(play)
        shot("games")
        play.tap()
        app.alerts.buttons["Play"].firstMatch.tap()
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 10))
        try press("R"); try press("G")
        shot("title")
        app.buttons["Start the game"].tap()

        let cell = app.buttons["cell-0-0"]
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

    func testHostAQuizLadder() throws {
        try act(["action": "load", "game_id": "family-quiz-ladder"])
        try press("G")
        app.launch()
        let start = app.buttons["Start the game"]
        XCTAssertTrue(start.waitForExistence(timeout: 30))
        start.tap()
        try waitForPhase(["choosing"], timeout: 60)     // the answers appear one by one
        try act(["action": "answer", "choice": "B"])
        let lock = app.buttons["Lock in B"]
        XCTAssertTrue(lock.waitForExistence(timeout: 5))
        shot("ladder")
        lock.tap()
        try waitForPhase(["result", "done"], timeout: 30)
        shot("ladder-result")
    }

    func testEverySettingsPage() throws {
        app.launch()
        XCTAssertTrue(app.buttons["Start the game"].waitForExistence(timeout: 30))
        openTab("Settings")
        // For the pages that load something from the hub, wait for that and not for a fixed label.
        for (page, expect) in [("game", "Time to buzz in"), ("sound", "Volume"), ("look", "Theme"), ("ai", "No AI assistants connected yet."),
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

    private func request(_ path: String, post: [String: Any]?) throws -> Data {
        var r = URLRequest(url: try XCTUnwrap(URL(string: "\(hub)/\(path)")), timeoutInterval: 10)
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
