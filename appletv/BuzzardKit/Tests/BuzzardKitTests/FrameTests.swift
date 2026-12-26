import XCTest
@testable import BuzzardKit

/// TVFrame (header, scores, transition keys), Addresses, Countdown and Money.
final class FrameTests: XCTestCase {
    let fixtures = FixtureTests()

    func frame(_ name: String) throws -> TVFrame { TVFrame.from(try fixtures.load(name)) }

    func testScoresStrip() throws {
        XCTAssertTrue(try frame("title-joined").scores.isEmpty)        // hidden before the start
        XCTAssertTrue(try frame("done").scores.isEmpty)                // the podium has them
        let board = try frame("board")
        XCTAssertEqual(board.scores.map(\.player.name), ["Dad", "Emma"])   // only who's playing
        XCTAssertFalse(board.scores.contains { $0.hot || $0.out })
        let answering = try frame("answering").scores
        XCTAssertEqual(answering.filter(\.hot).map(\.player.name), ["Emma"])
        let afterWrong = try frame("after-wrong").scores
        XCTAssertEqual(afterWrong.filter(\.out).map(\.player.name), ["Emma"])
        XCTAssertFalse(afterWrong.contains(where: \.hot))
    }

    func testCatchUpHandicap() throws {
        let json = #"""
        {"game":{"title":"X","started":true,"players":[
          {"id":"R","name":"Dad","score":3400,"playing":true,"catch_up_ms":200},
          {"id":"G","name":"Emma","score":400,"playing":true,"catch_up_ms":0},
          {"id":"B","name":"Sam","score":0,"playing":true}]}}
        """#
        let scores = TVFrame.from(try HubState.decode(Data(json.utf8))).scores
        XCTAssertEqual(scores.map(\.player.catchUpMs), [200, 0, 0])      // missing (an older hub): 0
    }

    func testHeaderAndExtras() throws {
        let open = try frame("open")
        XCTAssertEqual(open.title, "Fixture Night")
        XCTAssertEqual(open.message, "Buzz in!")
        XCTAssertEqual(open.ring, Ring(mode: "solid", color: "#ffffff"))     // all white the moment buzzing opens
        XCTAssertEqual(try frame("reading").ring?.mode, "off")                // and dark until then
        let done = try frame("done")
        XCTAssertEqual(done.message, "Dad wins!")
        XCTAssertEqual(done.leaderboard.map(\.name), ["Dad", "Emma"])
        XCTAssertEqual(done.leaderboard.first?.wins, 1)
        XCTAssertEqual(done.network?.https, "https://s1.buzzard.example.com")
    }

    func testTransitionKeys() throws {
        // A clue keeps one key from reading to the reveal, so it updates in place.
        let clue = try ["reading", "open", "answering", "after-wrong", "reveal"].map { try frame($0).key }
        XCTAssertEqual(Set(clue), ["clue0,0"])
        XCTAssertEqual(try frame("title").key, "title")
        XCTAssertEqual(try frame("title-joined").key, "title")
        XCTAssertEqual(try frame("board").key, "board")
        XCTAssertEqual(try frame("daily-double").key, "dd0,1")
        XCTAssertEqual(try frame("daily-double-clue").key, "clue0,1")
        XCTAssertEqual(try frame("final-wager").key, "final_wager")
        XCTAssertEqual(try frame("final-clue").key, "final_clue")
        XCTAssertEqual(try frame("done").key, "done")
    }

    func testDoneKeepsPlayersWhoWereWrongLast() throws {
        var s = try fixtures.load("done")
        s.game.players[0].excluded = true
        guard case let .done(standings, _, _) = Screen.from(s) else { return XCTFail() }
        XCTAssertEqual(standings.count, 2)
    }

    func testAddresses() {
        let lan = URL(string: "http://192.168.1.20")!
        let https = Addresses(network: Network(host: "buzzard.local", ip: "192.168.1.20", https: "https://s1.example.com"), base: lan)
        XCTAssertEqual(https.shown, "s1.example.com")
        XCTAssertEqual(https.hostURL, "https://s1.example.com/host")
        XCTAssertEqual(https.connectURL, "https://s1.example.com/connect")
        XCTAssertEqual(https.ip, "192.168.1.20")

        let plain = Addresses(network: Network(host: "buzzard.local", ip: "192.168.1.20"), base: lan)
        XCTAssertEqual(plain.hostURL, "http://buzzard.local/host")
        XCTAssertEqual(plain.ip, "192.168.1.20")

        // On its own hotspot there's no internet to check a certificate: the hotspot address.
        let hot = Addresses(network: Network(host: "buzzard.local", ip: "10.42.0.1", https: "https://s1.example.com",
                                             hotspot: .init(ssid: "BuzzardSetup", password: "pw")), base: lan)
        XCTAssertEqual(hot.hostURL, "http://10.42.0.1/host")
        XCTAssertNil(hot.ip)                                     // same as shown
        XCTAssertEqual(hot.hotspot?.ssid, "BuzzardSetup")

        // No network info (an older hub): where this app connected, with its port.
        let none = Addresses(network: nil, base: URL(string: "http://localhost:8765")!)
        XCTAssertEqual(none.hostURL, "http://localhost:8765/host")
        XCTAssertNil(none.ip)
        let ipOnly = Addresses(network: Network(ip: "192.168.1.20"), base: URL(string: "http://192.168.1.20:8000")!)
        XCTAssertEqual(ipOnly.shown, "192.168.1.20:8000")
        XCTAssertNil(ipOnly.ip)
    }

    func testRealNetworkShapes() throws {
        let json = #"{"game":{"title":"X"},"network":{"host":"buzzard.local","ip":null,"hotspot":{"ssid":"BuzzardSetup","password":"abc","url":"http://10.42.0.1"},"https":null},"leaderboard":"nonsense"}"#
        let s = try HubState.decode(Data(json.utf8))
        XCTAssertEqual(s.network?.hotspot?.ssid, "BuzzardSetup")
        XCTAssertNil(s.network?.https)
        XCTAssertTrue(s.leaderboard.isEmpty)                     // a bad field never breaks the state
        let odd = try HubState.decode(Data(#"{"game":{"title":"X"},"network":{"hotspot":false},"theme":7}"#.utf8))
        XCTAssertNil(odd.network?.hotspot)
        XCTAssertNil(odd.theme)
    }

    func testClock() {
        XCTAssertEqual([29.2, 0, -3, 60, 64.5].map(Countdown.clock), ["30", "0", "0", "1:00", "1:05"])
    }

    func testCountdown() {
        let now = Date(timeIntervalSince1970: 1000)
        XCTAssertEqual(Countdown.remaining(deadline: now.addingTimeInterval(5), window: 5, now: now), 1)
        XCTAssertEqual(Countdown.remaining(deadline: now.addingTimeInterval(2.5), window: 5, now: now), 0.5)
        XCTAssertEqual(Countdown.remaining(deadline: now.addingTimeInterval(-1), window: 5, now: now), 0)
        XCTAssertEqual(Countdown.remaining(deadline: now.addingTimeInterval(9), window: 5, now: now), 1)  // clock skew
        XCTAssertEqual(Countdown.remaining(deadline: now, window: 0, now: now), 0)
    }

    func testMoney() {
        XCTAssertEqual(Money.format(0), "$0")
        XCTAssertEqual(Money.format(1200), "$1,200")
        XCTAssertEqual(Money.format(-200), "\u{2212}$200")
        XCTAssertEqual(Money.format(12345), "$12,345")
    }
}
