import XCTest

/// Drives the app with the Siri Remote against a real hub: enter its address, see the game,
/// open the details with Play/Pause, press Menu and confirm, back at the picker. Needs a hub,
/// so it is skipped unless HUB_ADDRESS is set:
///   TEST_RUNNER_HUB_ADDRESS=https://buzzard.example.com xcodebuild test -scheme BuzzardTV \
///     -destination 'platform=tvOS Simulator,name=Apple TV 4K (4th generation)'
final class HubFlowTests: XCTestCase {
    func testEnterAddressConnectsAndMenuReturnsToPicker() throws {
        let address = try XCTUnwrap(ProcessInfo.processInfo.environment["HUB_ADDRESS"].flatMap { $0.isEmpty ? nil : $0 },
                                    "set TEST_RUNNER_HUB_ADDRESS to run this")
        let app = XCUIApplication()
        app.launchArguments = ["-hub", "", "-intro", "NO"]     // start at the picker, whatever was saved
        app.launch()
        let remote = XCUIRemote.shared

        let enter = app.buttons["Enter address"]
        XCTAssertTrue(enter.waitForExistence(timeout: 10))
        while !enter.hasFocus { remote.press(.down) }
        remote.press(.select)
        let field = app.textFields.firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        remote.press(.select)                       // opens the TV keyboard
        app.typeText(address + "\n")

        // Connected: the game shows (board or the placeholder for another screen).
        let game = app.otherElements["game"]
        XCTAssertTrue(game.waitForExistence(timeout: 20), "never connected to \(address)")
        attach(app, "connected")

        remote.press(.playPause)                    // connection details
        XCTAssertTrue(app.staticTexts["Play/Pause to close"].waitForExistence(timeout: 3))
        attach(app, "details")
        remote.press(.playPause)

        remote.press(.menu)                         // asks first while connected
        let leave = app.alerts.buttons["Choose another hub"].firstMatch
        XCTAssertTrue(leave.waitForExistence(timeout: 5))
        while !leave.hasFocus { remote.press(.up) }
        remote.press(.select)
        XCTAssertTrue(app.buttons["Enter address"].waitForExistence(timeout: 5))
        attach(app, "picker")
    }

    private func attach(_ app: XCUIApplication, _ name: String) {
        let a = XCTAttachment(screenshot: app.screenshot())
        a.name = name
        a.lifetime = .keepAlways
        add(a)
    }
}
