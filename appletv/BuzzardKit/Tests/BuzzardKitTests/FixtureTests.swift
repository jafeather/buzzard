import XCTest
@testable import BuzzardKit

/// Decodes every real hub state in appletv/Fixtures (made by software/tools/tv_fixtures.py) and
/// checks what each screen may show.
final class FixtureTests: XCTestCase {
    static let dir = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().appendingPathComponent("Fixtures")

    func load(_ name: String) throws -> HubState {
        let files = try FileManager.default.contentsOfDirectory(atPath: Self.dir.path)
        let file = try XCTUnwrap(files.first { $0.dropFirst(3) == "\(name).json" }, "no fixture \(name)")
        return try HubState.decode(Data(contentsOf: Self.dir.appendingPathComponent(file)))
    }

    func testEveryFixtureDecodes() throws {
        let files = try FileManager.default.contentsOfDirectory(atPath: Self.dir.path).filter { $0.hasSuffix(".json") }
        XCTAssertGreaterThanOrEqual(files.count, 26)
        for f in files {
            let s = try HubState.decode(Data(contentsOf: Self.dir.appendingPathComponent(f)))
            XCTAssertEqual(s.game.players.count, 4, f)
            XCTAssertEqual(s.theme?.id, "classic", f)
            _ = Screen.from(s)
        }
    }

    func testTitleShowsWhoJoined() throws {
        guard case let .title(game, joined, everyone) = Screen.from(try load("title-joined")) else { return XCTFail() }
        XCTAssertEqual(game, "Fixture Night")
        XCTAssertEqual(joined.map(\.name), ["Dad", "Emma"])
        XCTAssertEqual(everyone.count, 4)
        guard case let .title(_, nobody, _) = Screen.from(try load("title")) else { return XCTFail() }
        XCTAssertTrue(nobody.isEmpty)
    }

    func testBoard() throws {
        guard case let .board(cats, _) = Screen.from(try load("board")) else { return XCTFail() }
        XCTAssertEqual(cats.map(\.name), ["Space", "Animals"])
        XCTAssertEqual(cats[0].clues.map(\.value), [200, 400])
    }

    func testClueFlow() throws {
        guard case let .clue(cat, value, dd, text, open, _, who, resp) = Screen.from(try load("reading")) else { return XCTFail() }
        XCTAssertEqual([cat, text], ["Space", "The planet we live on"])
        XCTAssertEqual(value, 200)
        XCTAssertFalse(open); XCTAssertFalse(dd); XCTAssertNil(who); XCTAssertNil(resp)
        guard case let .clue(_, _, _, _, open2, deadline, _, _) = Screen.from(try load("open")) else { return XCTFail() }
        XCTAssertTrue(open2); XCTAssertNotNil(deadline)
        guard case let .clue(_, _, _, _, _, _, who3, _) = Screen.from(try load("answering")) else { return XCTFail() }
        XCTAssertEqual(who3?.name, "Emma")
        guard case let .clue(_, _, _, _, _, _, _, resp4) = Screen.from(try load("reveal")) else { return XCTFail() }
        XCTAssertEqual(resp4, "What is Earth?")
    }

    func testNoResponseBeforeTheReveal() throws {
        for name in ["title", "title-joined", "board", "reading", "open", "answering", "after-wrong",
                     "daily-double", "daily-double-clue", "final-wager", "final-clue"] {
            XCTAssertNil(Screen.from(try load(name)).visibleResponse, name)
        }
    }

    func testDailyDoubleAndFinal() throws {
        guard case let .dailyDouble(cat, _) = Screen.from(try load("daily-double")) else { return XCTFail() }
        XCTAssertEqual(cat, "Space")
        guard case let .clue(_, value, dd, _, _, _, _, _) = Screen.from(try load("daily-double-clue")) else { return XCTFail() }
        XCTAssertEqual(value, 300)                 // the wager, not the board value
        XCTAssertTrue(dd)
        guard case let .finalCategory(fc) = Screen.from(try load("final-wager")) else { return XCTFail() }
        XCTAssertEqual(fc, "Oceans")
        guard case let .finalClue(_, text, timer, seconds, deadline) = Screen.from(try load("final-clue")) else { return XCTFail() }
        XCTAssertEqual(timer, .ready); XCTAssertEqual(seconds, 30); XCTAssertNil(deadline)
        guard case let .finalClue(_, _, running, _, end) = Screen.from(try load("final-timer")) else { return XCTFail() }
        XCTAssertEqual(running, .running); XCTAssertNotNil(end)
        XCTAssertEqual(text, "The largest ocean on Earth")
        guard case let .done(standings, winners, resp) = Screen.from(try load("done")) else { return XCTFail() }
        XCTAssertEqual(standings.first?.id, winners.first?.id)
        XCTAssertEqual(resp, "What is the Pacific?")
    }

    func testUnknownFieldsAndPhasesDontBreak() throws {
        let json = #"{"game":{"title":"X","started":true,"phase":"some_new_phase","categories":[],"players":[],"brand_new":1},"extra":{}}"#
        let s = try HubState.decode(Data(json.utf8))
        XCTAssertEqual(s.game.phase, .unknown)
        guard case .board = Screen.from(s) else { return XCTFail() }
    }

    func testSocketURL() {
        XCTAssertEqual(HubConnection(base: URL(string: "https://s1.example.com")!).socketURL.absoluteString,
                       "wss://s1.example.com/ws?page=tv&audio=apple")
        XCTAssertEqual(HubConnection(base: URL(string: "http://192.168.1.20")!).socketURL.absoluteString,
                       "ws://192.168.1.20/ws?page=tv&audio=apple")
        XCTAssertEqual(HubConnection(base: URL(string: "http://h")!).url("/static/img/logo.webp")?.absoluteString,
                       "http://h/static/img/logo.webp")
    }
}
