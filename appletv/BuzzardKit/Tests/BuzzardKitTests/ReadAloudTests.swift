import XCTest
@testable import BuzzardKit

/// Read aloud: decoding the hub's fields, TVFrame's BUZZ NOW, and ReadPlayer.
final class ReadAloudTests: XCTestCase {
    func state(phase: String = "reading", read seq: Int? = nil, on: Bool = true, volume: Int = 80,
               readAloud: Bool = true, openAfter: Bool = false, opensAt: Double? = nil,
               urls: [String] = ["/tts/a.mp3", "/tts/b.mp3"], confirm: String? = nil) throws -> HubState {
        let read = seq.map { #"{"key":"k\#($0)","url":"/tts/k\#($0).mp3","ms":2400,"seq":\#($0),"started":1767225600.5}"# } ?? "null"
        let opens = opensAt.map { "\($0)" } ?? "null"
        let urlMap = urls.enumerated().map { #""c\#($0.offset)":"\#($0.element)""# }.joined(separator: ",")
        let ask = confirm.map { #","confirm":"\#($0)""# } ?? ""
        let json = #"""
        {"game":{"title":"X","started":true,"phase":"\#(phase)","read":\#(read),"opens_at":\#(opens),
          "categories":[{"name":"Space","clues":[{"value":200,"used":false}]}],"current":[0,0],
          "clue":{"clue":"The planet we live on","response":"What is Earth?","value":200},
          "settings":{"sound_on":\#(on),"volume":\#(volume),"read_aloud":\#(readAloud),"open_after_reading":\#(openAfter)}},
         "audio":{"available":true,"urls":{\#(urlMap)}\#(ask)}}
        """#
        return try HubState.decode(Data(json.utf8))
    }

    func testDecoding() throws {
        let s = try state(read: 3, opensAt: 1767225603.2)
        XCTAssertEqual(s.game.read, Reading(key: "k3", url: "/tts/k3.mp3", ms: 2400, seq: 3, started: 1767225600.5))
        XCTAssertEqual(s.game.opensAt, 1767225603.2)
        XCTAssertTrue(s.game.settings.readAloud)
        XCTAssertEqual(s.audioURLs, ["/tts/a.mp3", "/tts/b.mp3"])
        // The fixtures come from a hub with no voice: no reading, nothing to fetch.
        let fixture = try FixtureTests().load("reading")
        XCTAssertNil(fixture.game.read)
        XCTAssertTrue(fixture.audioURLs.isEmpty)
        XCTAssertFalse(fixture.game.settings.readAloud)
    }

    /// The hub asks once every reading is made; again after a reconnect, because the answer may be lost.
    func testConfirming() throws {
        var out: [ReadPlayer.Action] = []
        let rp = ReadPlayer { out.append($0) }
        let urls = ["/tts/a.mp3", "/tts/b.mp3"]
        try rp.update(state())
        try rp.update(state(confirm: "t1"))
        try rp.update(state(confirm: "t1"))
        try rp.update(state())                                       // the hub has heard enough
        XCTAssertEqual(out, [.prefetch(urls), .prefetch(urls, confirm: "t1")])
        try rp.update(state(confirm: "t2"))
        rp.reset()
        try rp.update(state(confirm: "t2"))
        XCTAssertEqual(out.suffix(2), [.prefetch(urls, confirm: "t2"), .prefetch(urls, confirm: "t2")])
        let m = try JSONDecoder().decode([String: [String: AnyValue]].self, from: Data(HubConnection.gotAudioMessage("t2", fetched: 2).utf8))
        XCTAssertEqual(m, ["audio": ["token": .text("t2"), "fetched": .number(2)]])
    }

    private enum AnyValue: Decodable, Equatable {
        case text(String), number(Int)
        init(from d: Decoder) throws {
            let c = try d.singleValueContainer()
            if let n = try? c.decode(Int.self) { self = .number(n) } else { self = .text(try c.decode(String.self)) }
        }
    }

    func testFrame() throws {
        let reading = TVFrame.from(try state(read: 1, opensAt: 1767225603.2))
        XCTAssertFalse(reading.buzzNow)
        let open = TVFrame.from(try state(phase: "open", opensAt: 1767225603.2))
        XCTAssertTrue(open.buzzNow)
        XCTAssertTrue(TVFrame.from(try state(phase: "open", readAloud: false, openAfter: true)).buzzNow)
        XCTAssertFalse(TVFrame.from(try state(phase: "open", readAloud: false)).buzzNow)  // the host opened it
    }

    func testReadPlayer() throws {
        var out: [ReadPlayer.Action] = []
        let rp = ReadPlayer { out.append($0) }
        let v80 = Float(0.8) * Float(0.8)
        try rp.update(state(read: 4))                                // connecting mid-reading
        XCTAssertEqual(out, [.prefetch(["/tts/a.mp3", "/tts/b.mp3"])])
        try rp.update(state(read: 4))
        XCTAssertEqual(out.count, 1)                                 // not started late
        try rp.update(state(phase: "open"))                          // reading over
        XCTAssertEqual(out.last, .stop)
        try rp.update(state(read: 5))
        XCTAssertEqual(out.last, .play(url: "/tts/k5.mp3", volume: v80))
        try rp.update(state(read: 5))
        XCTAssertEqual(out.count, 3)                                 // each seq once
        try rp.update(state(read: 5, volume: 50))
        XCTAssertEqual(out.last, .volume(0.25))
        try rp.update(state(read: 6, volume: 50))                    // Replay: a new seq
        XCTAssertEqual(out.last, .play(url: "/tts/k6.mp3", volume: 0.25))
        try rp.update(state(read: 6, on: false, volume: 50))         // sound off mid-reading
        XCTAssertEqual(out.last, .stop)
        try rp.update(state(read: 7, on: false))                     // off: a new one doesn't play
        XCTAssertEqual(out.last, .stop)
        try rp.update(state(read: 7, on: false, urls: []))           // reading turned off: nothing to fetch
        XCTAssertEqual(out.last, .prefetch([]))
        rp.reset()                                                   // reconnected mid-reading
        let n = out.count
        try rp.update(state(read: 8, on: false, urls: []))
        XCTAssertEqual(out.count, n)
    }
}
