import XCTest
@testable import BuzzardKit

/// The quiz ladder's screens, from the hub's real states (appletv/Fixtures 15-26).
final class LadderTests: XCTestCase {
    let fixtures = FixtureTests()
    struct NotAQuestion: Error { var name: String }

    func question(_ name: String) throws -> LadderQuestion {
        guard case let .ladder(q) = Screen.from(try fixtures.load(name)) else { throw NotAQuestion(name: name) }
        return q
    }

    func testEveryLadderFixtureIsALadderScreen() throws {
        for name in ["question", "choosing", "selected", "menu", "fifty", "family", "locked", "right", "wrong"] {
            guard case .ladder = Screen.from(try fixtures.load("ladder-\(name)")) else { return XCTFail(name) }
        }
    }

    func testTitle() throws {
        guard case let .ladderTitle(game, levels, nobody, everyone) = Screen.from(try fixtures.load("ladder-title")) else { return XCTFail() }
        XCTAssertEqual(game, "Fixture Climb")
        XCTAssertEqual(levels, 10)
        XCTAssertNil(nobody)
        XCTAssertEqual(everyone.count, 4)
        guard case let .ladderTitle(_, _, seat, _) = Screen.from(try fixtures.load("ladder-title-seated")) else { return XCTFail() }
        XCTAssertEqual(seat?.name, "Emma")
    }

    func testAnswersAppearOneByOne() throws {
        let q = try question("ladder-question")
        XCTAssertEqual(q.answers.map { $0.look == .hidden }, [false, false, true, true])
        XCTAssertEqual(q.answers[2].text, "")                      // not even in the view's data yet
        XCTAssertEqual(q.prompt, .none)
        XCTAssertEqual(try question("ladder-choosing").answers.map(\.look), [.plain, .plain, .plain, .plain])
    }

    func testTheRightAnswerIsOnlyMarkedWithTheResult() throws {
        for name in ["title", "title-seated", "question", "choosing", "selected", "menu", "fifty", "family", "locked"] {
            let screen = Screen.from(try fixtures.load("ladder-\(name)"))
            XCTAssertNil(screen.visibleResponse, name)
            if case let .ladder(q) = screen {
                XCTAssertNil(q.note, name)
                XCTAssertFalse(q.answers.contains { $0.look == .right || $0.look == .wrong }, name)
            }
        }
        XCTAssertEqual(Screen.from(try fixtures.load("ladder-right")).visibleResponse, "Honey")
        XCTAssertEqual(Screen.from(try fixtures.load("ladder-wrong")).visibleResponse, "Mars")
        XCTAssertEqual(try question("ladder-right").note, "A hive stores honey for the winter.")
    }

    func testChoosingLockingAndResults() throws {
        let sel = try question("ladder-selected")
        let letter = try XCTUnwrap(sel.answers.first { $0.look == .chosen }).id
        XCTAssertEqual(sel.answers.filter { $0.look == .faded }.count, 3)
        XCTAssertEqual(sel.prompt, .confirm(letter: letter, family: false))
        XCTAssertEqual(try question("ladder-locked").answers.filter { $0.look == .locked }.count, 1)
        let wrong = try question("ladder-wrong")
        XCTAssertEqual(wrong.answers.filter { $0.look == .wrong }.count, 1)
        XCTAssertEqual(wrong.prompt, .text("No safe level reached yet: $0. Press any button to go on"))
    }

    func testLifelines() throws {
        let menu = try question("ladder-menu")
        XCTAssertTrue(menu.menu)
        XCTAssertEqual(menu.lifelines.map(\.usable), [true, true, false])          // no spare question in this game
        XCTAssertEqual(menu.lifelines[2].about, "None left at this level")
        let fifty = try question("ladder-fifty")
        XCTAssertFalse(fifty.menu)
        XCTAssertEqual(fifty.answers.filter { $0.look == .gone }.map(\.text), ["", ""])
        XCTAssertEqual(fifty.lifelines[0].about, "Already used")
        let family = try question("ladder-family")
        XCTAssertNotNil(family.deadline)
        XCTAssertEqual(family.window, 45)
    }

    func testMoneyLadder() throws {
        let q = try question("ladder-wrong")
        XCTAssertEqual(q.rungs.count, 10)
        XCTAssertEqual(q.rungs.prefix(4).map(\.look), [.won, .now, .safe, .plain])
        XCTAssertEqual(q.rungs.last?.prize, 1_000_000)
    }

    func testDone() throws {
        let s = try fixtures.load("ladder-done")
        guard case let .ladderDone(r) = Screen.from(s) else { return XCTFail() }
        XCTAssertEqual(r.seat?.name, "Emma")
        XCTAssertEqual(r.takeHome, 0)
        XCTAssertEqual(r.summary, "1 right · missed question 2 · 1 lifeline left")
        XCTAssertEqual(TVFrame.from(s).leaderboard.map(\.name), ["Emma"])
    }

    func testFrame() throws {
        // One key per question, so it updates in place; the scores strip stays away.
        let names = ["question", "choosing", "selected", "menu", "fifty", "family", "locked", "right"]
        let frames = try names.map { TVFrame.from(try fixtures.load("ladder-\($0)")) }
        XCTAssertEqual(Set(frames.map(\.key)), ["ladder1"])
        XCTAssertTrue(frames.allSatisfy(\.scores.isEmpty))
        XCTAssertEqual(TVFrame.from(try fixtures.load("ladder-wrong")).key, "ladder2")
        XCTAssertEqual(TVFrame.from(try fixtures.load("ladder-title")).key, "title")
        XCTAssertEqual(TVFrame.from(try fixtures.load("ladder-done")).key, "done")
    }

    func testSounds() {
        for type in ["question", "select", "lock", "safe", "top", "lifeline", "family_over", "walked", "over"] {
            XCTAssertTrue(Sounds.types.contains(type), type)
            let s = Sounds.render(type, player: "B") ?? []
            XCTAssertGreaterThan(s.map(abs).max() ?? 0, 0.02, type)
            XCTAssertLessThan(s.suffix(400).map(abs).max() ?? 1, 0.002, type)     // no click at the end
        }
        XCTAssertNotEqual(Sounds.render("select", player: "R"), Sounds.render("select", player: "Y"))
        XCTAssertEqual(Sounds.render("safe", theme: "christmas"), Sounds.render("safe"))
    }

    func testABrokenLadderStillShowsSomething() throws {
        let s = try HubState.decode(Data(#"{"game":{"title":"X","started":true,"phase":"choosing","ladder":{"prizes":"?"}}}"#.utf8))
        guard case let .ladder(q) = Screen.from(s) else { return XCTFail() }
        XCTAssertTrue(q.answers.isEmpty)
    }
}
