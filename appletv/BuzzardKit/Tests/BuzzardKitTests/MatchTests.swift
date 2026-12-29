import XCTest
@testable import BuzzardKit

/// Multi-round games: the round and its host on every screen, and making one, against the hub's real states.
final class MatchTests: XCTestCase {
    func load(_ name: String) throws -> HostState { try HostTests().load(name) }
    func frame(_ name: String) throws -> TVFrame { TVFrame.from(try load(name).hub) }

    func testTheTitleSaysTheRoundAndItsHost() throws {
        let g = try load("match-title").game, m = try XCTUnwrap(g.match)
        XCTAssertEqual(m.titleLine, "Family Night · Round 1 of 2 · Dad hosts")
        XCTAssertEqual(g.players.filter(\.hosting).map(\.name), ["Dad"])
        XCTAssertNil(ScreenTap.seat("R").action(g))             // the host can't join …
        XCTAssertEqual(ScreenTap.seat("Y").action(g), .join("Y", true))
        XCTAssertNil(m.handOver)                                // whoever set it up has the phone already
        XCTAssertNil(try load("title").game.match)
        XCTAssertNotEqual(try frame("match-title").key, try frame("match-title-2").key)     // a new screen
    }

    func testTheHostsScoreStaysUpDuringTheRound() throws {
        let f = try frame("match-reading")
        XCTAssertEqual(f.title, "Fixture Food · Round 1 of 2")
        XCTAssertEqual(f.scores.map(\.player.name), ["Dad", "Emma", "Blue"])
        XCTAssertEqual(f.scores.map(\.player.hosting), [true, false, false])
    }

    func testARoundIsOverButNotTheGame() throws {
        let s = try load("match-round-over"), m = try XCTUnwrap(s.game.match), f = try frame("match-round-over")
        XCTAssertEqual(m.overText, "Round 1 of 2 is over")
        XCTAssertEqual(m.nextText, "Round 2 is next: Emma hosts")
        XCTAssertEqual(m.nextGame, "fixture-night")
        XCTAssertEqual(f.message, "Emma leads!")
        XCTAssertTrue(f.leaderboard.isEmpty)
        guard case let .done(standings, winners, _) = f.screen else { return XCTFail() }
        XCTAssertEqual(standings.map(\.name), ["Emma", "Dad", "Blue"])       // the host is on the podium too
        XCTAssertEqual(winners.map(\.name), ["Emma"])
        let h = HostScreen(s.game)
        XCTAssertEqual([h.phase, h.message], ["Round 1 of 2 is over", "Emma leads!"])
        XCTAssertFalse(h.playing)
        XCTAssertEqual(CouchStep(s.game, checking: false), .roundOver(m))
    }

    func testAfterTheLastRoundTheGameIsOver() throws {
        var s = try load("match-round-over")
        s.hub.game.match?.last = true
        s.hub.game.match?.nextHost = nil
        XCTAssertEqual(HostScreen(s.game).phase, "Game over")
        XCTAssertEqual(CouchStep(s.game, checking: false), .done)
        XCTAssertNil(s.game.match?.overText); XCTAssertNil(s.game.match?.nextText)
    }

    func testTheScreenIsCoveredForEachNewHost() throws {
        var m = try XCTUnwrap(try load("match-title-2").game.match)
        let first = try XCTUnwrap(m.handOver)
        m.host = .init(player: nil, name: "Grandma")
        XCTAssertNotEqual(m.handOver, first)
        XCTAssertEqual(m.host.text, "Grandma hosts")
        m.host.name = ""
        XCTAssertEqual(m.titleLine, "Family Night · Round 2 of 2")
    }

    func testInTheLibrary() throws {
        let games = try load("match-title-2").games, g = try XCTUnwrap(games.first { $0.id == "family-night" })
        XCTAssertEqual(g.summary, "Multi-round game · 2 rounds · goes on with round 2")
        XCTAssertEqual(g.rounds?.map(\.title), ["Fixture Food", "Fixture Night"])
        XCTAssertEqual(g.rounds?.map(\.host), ["Dad", ""])
        XCTAssertNil(games.first { $0.id == "fixture-food" }?.rounds)
    }

    // MARK: making one

    func library(_ n: Int, played: [Int: Double] = [:]) throws -> [GameInfo] {
        try (0..<n).map { i in
            let p = played[i].map { ",\"played_at\":\($0)" } ?? ""
            return try JSONDecoder().decode(GameInfo.self, from: Data("{\"id\":\"b\(i)\",\"title\":\"B\(i)\"\(p)}".utf8))
        } + [JSONDecoder().decode(GameInfo.self, from: Data(#"{"id":"l","title":"L","game_type":"ladder"}"#.utf8))]
    }

    func testANewOneStartsWithFreshBoardsAndARoundEach() throws {
        let players = try load("match-title").game.players          // Dad, Emma, and two without a name
        var d = try XCTUnwrap(MatchDraft(games: try library(5, played: [0: 200, 1: 100]), players: players))
        XCTAssertEqual(d.boards.map(\.id), ["b0", "b1", "b2", "b3", "b4"])
        XCTAssertEqual(d.rounds.map(\.game), ["b2", "b3"])
        d.setCount(4)
        XCTAssertEqual(d.rounds.map(\.game), ["b2", "b3", "b4", "b1"])       // played longest ago
        d.setGame("b3", round: 0)
        XCTAssertEqual(d.rounds.map(\.game), ["b3", "b2", "b4", "b1"])       // never twice
        d.setGame("b0", round: 0)
        XCTAssertEqual(d.rounds.map(\.game), ["b0", "b2", "b4", "b1"])
        d.setCount(9)
        XCTAssertEqual(d.rounds.count, 4)
        d.setCount(1)
        XCTAssertEqual(d.rounds.count, 2)
    }

    func testNotEnoughBoards() throws {
        XCTAssertNil(MatchDraft(games: try library(1), players: []))
        let d = try XCTUnwrap(MatchDraft(games: try library(3), players: []))
        XCTAssertEqual(d.most, 3)
        XCTAssertEqual(d.rounds.count, 3)
    }

    func testWhatIsSaved() throws {
        var d = try XCTUnwrap(MatchDraft(games: try library(2), players: []))
        d.setHost("Emma", round: 1)
        d.finals = .last
        XCTAssertEqual(d.json, .object(["game_type": "match", "title": "Multi-round game", "finals": "last", "rounds": .array([
            .object(["game_id": "b0"]), .object(["game_id": "b1", "host": "Emma"])])]))
        XCTAssertEqual(HubAction.roundHost(nil).body, .object(["action": "round_host", "player": "none"]))
        XCTAssertEqual(HubAction.roundHost("R").body, .object(["action": "round_host", "player": "R"]))
    }
}
