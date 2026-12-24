import XCTest
@testable import BuzzardKit

/// Playing on an iPad without a TV or a host: what a tap does, and what comes next.
final class CouchTests: XCTestCase {
    func game(_ name: String) throws -> GameState { try state(name).game }
    func state(_ name: String) throws -> HubState {
        let dir = FixtureTests.dir
        let file = try XCTUnwrap(FileManager.default.contentsOfDirectory(atPath: dir.path).first { $0.dropFirst(3) == "\(name).json" })
        return try HubState.decode(Data(contentsOf: dir.appendingPathComponent(file)))
    }

    func testPickingAClue() throws {
        var g = try game("board")
        XCTAssertEqual(ScreenTap.pick(0, 1).action(g), .select(0, 1))
        XCTAssertNil(ScreenTap.pick(0, 99).action(g))
        g.categories[0].clues[1].used = true
        XCTAssertNil(ScreenTap.pick(0, 1).action(g))
        XCTAssertNil(ScreenTap.pick(0, 0).action(try game("reading")))
    }

    func testJoiningAndLeaving() throws {
        let g = try game("title-joined")
        for p in g.players { XCTAssertEqual(ScreenTap.seat(p.id).action(g), .join(p.id, !p.joined)) }
        XCTAssertNil(ScreenTap.seat("R").action(try game("board")))
    }

    func testStepsOfAClue() throws {
        XCTAssertEqual(CouchStep(try game("title"), checking: false), .title)
        XCTAssertEqual(CouchStep(try game("reading"), checking: false), .reading(byItself: false))
        XCTAssertEqual(CouchStep(try game("open"), checking: false), .buzz)
        let g = try game("answering"), who = try XCTUnwrap(g.player(g.winner))
        XCTAssertEqual(CouchStep(g, checking: false), .answering(who))
        XCTAssertEqual(CouchStep(g, checking: true), .check(who))
        XCTAssertEqual(CouchStep(try game("reveal"), checking: false), .answered)
        XCTAssertEqual(CouchStep(try game("done"), checking: false), .done)
    }

    func testTheAnswerStaysHiddenUntilSomeoneChecks() throws {
        let s = try state("answering"), f = TVFrame.from(s)
        XCTAssertNil(f.screen.visibleResponse)
        XCTAssertEqual(f.showingAnswer(s.game).screen.visibleResponse, s.game.clue?.response)
        let board = TVFrame.from(try state("board"))
        XCTAssertEqual(board.showingAnswer(s.game), board)
    }

    func testCheckingEndsWithTheMoment() throws {
        var g = try game("answering")
        let first = try XCTUnwrap(Couch.moment(g))
        g.winner = g.winner == "R" ? "G" : "R"
        XCTAssertNotEqual(Couch.moment(g), first)               // the next player's answer isn't given away
        for name in ["board", "reading", "open", "reveal", "final-wager", "ladder-choosing"] {
            XCTAssertNil(Couch.moment(try game(name)), name)
        }
        XCTAssertNotNil(Couch.moment(try game("final-clue")))
    }

    func testFinal() throws {
        var g = try game("final-wager")
        g.final?.wagers = [:]
        guard case let .finalWagers(players, waiting) = CouchStep(g, checking: false) else { return XCTFail("no wagers") }
        XCTAssertEqual(players.map(\.id), g.players.map(\.id).filter { g.final!.finalists.contains($0) })
        XCTAssertEqual(waiting, players.filter { $0.score > 0 })
        for p in waiting { g.final?.wagers[p.id] = 0 }
        XCTAssertEqual(CouchStep(g, checking: false), .finalWagers(players: players, waiting: []))

        let c = try game("final-clue")
        XCTAssertEqual(CouchStep(c, checking: false), .finalClue)
        guard case let .finalCheck(answer, left) = CouchStep(c, checking: true) else { return XCTFail("no answer") }
        XCTAssertEqual(answer, "What is the Pacific?")
        XCTAssertFalse(left.isEmpty)
    }

    func testQuizLadder() throws {
        let c = try game("ladder-choosing"), s = try game("ladder-selected")
        XCTAssertEqual(CouchStep(try game("ladder-question"), checking: false), .wait)
        XCTAssertEqual(CouchStep(c, checking: false), .choose)
        XCTAssertEqual(CouchStep(try game("ladder-menu"), checking: false), .menu)
        XCTAssertEqual(ScreenTap.answer("B").action(c), .answer("B"))
        XCTAssertNil(ScreenTap.answer("B").action(try game("ladder-question")))
        let chosen = try XCTUnwrap(s.ladder?.selected)
        XCTAssertEqual(CouchStep(s, checking: false), .confirm(chosen))
        XCTAssertNil(ScreenTap.answer(chosen).action(s))        // locking in is a button of its own
        XCTAssertEqual(ScreenTap.lifeline("A").action(c), .lifeline("fifty_fifty"))
        XCTAssertEqual(ScreenTap.lifeline("B").action(c), .lifeline("ask_family"))
        XCTAssertNil(ScreenTap.lifeline("C").action(c))         // the fixture has no spare to swap to
        XCTAssertEqual(ScreenTap.walkAway.action(c), .walkAway)
        XCTAssertEqual(CouchStep(try game("ladder-right"), checking: false), .next("Next question"))
        XCTAssertEqual(CouchStep(try game("ladder-locked"), checking: false), .wait)
    }

    func testWagers() throws {
        var p = try XCTUnwrap(try game("daily-double").players.first)
        p.maxWager = 1000
        let w = Wager.dailyDouble(p)
        XCTAssertEqual(w.range, 5...1000)
        XCTAssertEqual(w.start, 500)
        XCTAssertEqual(w.step(500, up: true), 600)
        XCTAssertEqual(w.step(1000, up: true), 1000)
        XCTAssertEqual(w.step(250, up: false), 200)
        XCTAssertEqual(w.step(200, up: false), 100)
        XCTAssertEqual(w.step(100, up: false), 5)
        XCTAssertEqual(w.step(5, up: true), 100)
        p.score = 700
        XCTAssertEqual(Wager.final(p).range, 0...700)
        XCTAssertEqual(Wager.final(p).start, 300)
        XCTAssertEqual(Wager.final(p).half, 350)
        p.score = -200
        XCTAssertEqual(Wager.final(p).range, 0...0)
        XCTAssertEqual(Wager.final(p).step(0, up: true), 0)
    }
}
