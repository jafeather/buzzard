import XCTest
@testable import BuzzardKit

/// Who buzzed when, on the cards and in the buzzer test.
final class BuzzTests: XCTestCase {
    let fixtures = FixtureTests()

    func testTagsOnTheCards() throws {
        let s = try fixtures.load("buzz-times")
        let tags = Dictionary(uniqueKeysWithValues: TVFrame.from(s).scores.map { ($0.player.id, $0.player.buzz?.tags.map(\.text) ?? []) })
        XCTAssertEqual(tags["G"], ["1ST"])
        XCTAssertEqual(tags["R"], ["+84 ms"])
        XCTAssertEqual(tags["Y"], ["EARLY", "+310 ms"])
        XCTAssertEqual(tags["B"], ["TOO EARLY"])
        XCTAssertTrue(try fixtures.load("open").game.players.allSatisfy { $0.buzz == nil })
        let locked = try JSONDecoder().decode(Buzz.self, from: Data(#"{"first":false,"behind_ms":null,"early":true,"locked_out":true}"#.utf8))
        XCTAssertEqual(locked.tags.map(\.text), ["LOCKED OUT"])
        XCTAssertEqual(Buzz.ms(8.44), "8.4 ms")
    }

    func testBuzzerTestCoversTheGame() throws {
        XCTAssertNil(TVFrame.from(try fixtures.load("board")).buzzTest)
        let ready = TVFrame.from(try fixtures.load("buzz-test-ready"))
        XCTAssertEqual(ready.key, "buzztest")
        XCTAssertEqual(ready.buzzTest?.phase, .ready)
        let t = try XCTUnwrap(TVFrame.from(try fixtures.load("buzz-test-result")).buzzTest)
        XCTAssertEqual(t.headline, "Emma wins!")
        XCTAssertEqual(t.ranked.map(\.id), ["G", "R", "Y", "B"])
        XCTAssertEqual(t.ranked.map(\.result), ["FIRST", "+29 ms", "+39 ms", "+119 ms"])
        XCTAssertEqual(t.ranked[0].detail, "212 ms after GO")
        XCTAssertEqual(t.ranked[0].wins, "5 wins")
        XCTAssertEqual(t.ranked[0].usually, "usually first")
        XCTAssertEqual(t.verdict.slow, ["B"])
        XCTAssertTrue(t.verdictText.contains("behind the others. Swap buttons"), t.verdictText)
    }

    func testCountdownNumbers() throws {
        let t = try XCTUnwrap(try fixtures.load("buzz-test-result").buzzTest)
        XCTAssertEqual([3.4, 3, 2.99, 1.2, 1, 0.01, 0, -2].map { t.count(left: $0) }, [3, 3, 3, 2, 1, 1, 0, 0])
    }
}
