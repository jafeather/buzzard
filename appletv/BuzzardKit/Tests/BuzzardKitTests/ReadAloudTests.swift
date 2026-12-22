import XCTest
@testable import BuzzardKit

/// Read aloud: decoding the hub's fields, TVFrame's countdown and BUZZ NOW, and ReadPlayer.
final class ReadAloudTests: XCTestCase {
    func state(phase: String = "reading", read seq: Int? = nil, on: Bool = true, volume: Int = 80,
               readAloud: Bool = true, openAfter: Bool = false, opensAt: Double? = nil,
               urls: [String] = ["/tts/a.mp3", "/tts/b.mp3"]) throws -> HubState {
        let read = seq.map { #"{"key":"k\#($0)","url":"/tts/k\#($0).mp3","ms":2400,"seq":\#($0),"started":1767225600.5}"# } ?? "null"
        let opens = opensAt.map { "\($0)" } ?? "null"
        let urlMap = urls.enumerated().map { #""c\#($0.offset)":"\#($0.element)""# }.joined(separator: ",")
        let json = #"""
        {"game":{"title":"X","started":true,"phase":"\#(phase)","read":\#(read),"opens_at":\#(opens),
          "categories":[{"name":"Space","clues":[{"value":200,"used":false}]}],"current":[0,0],
          "clue":{"clue":"The planet we live on","response":"What is Earth?","value":200},
          "settings":{"sound_on":\#(on),"volume":\#(volume),"read_aloud":\#(readAloud),"open_after_reading":\#(openAfter)}},
         "audio":{"available":true,"urls":{\#(urlMap)}}}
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

    func testFrame() throws {
        let reading = TVFrame.from(try state(read: 1, opensAt: 1767225603.2))
        XCTAssertEqual(reading.opensAt, Date(timeIntervalSince1970: 1767225603.2))
        XCTAssertFalse(reading.buzzNow)
        let open = TVFrame.from(try state(phase: "open", opensAt: 1767225603.2))
        XCTAssertNil(open.opensAt)                                  // only while reading
        XCTAssertTrue(open.buzzNow)
        XCTAssertTrue(TVFrame.from(try state(phase: "open", readAloud: false, openAfter: true)).buzzNow)
        XCTAssertFalse(TVFrame.from(try state(phase: "open", readAloud: false)).buzzNow)  // the host opened it
    }

    func testRingCountdown() {
        let start = Date(timeIntervalSince1970: 1000)
        let c = ReadingCountdown(opensAt: start.addingTimeInterval(4), from: start)
        let ring = { (t: Double) in
            (0..<16).map { ReadingCountdown.ringOpacity(dot: $0, remaining: c.remaining(now: start.addingTimeInterval(t))) }
        }
        XCTAssertEqual(ring(0), [Double](repeating: 1, count: 16))                       // all lit
        // Halfway: the first 8, clockwise from the top, are out.
        XCTAssertEqual(ring(2), [Double](repeating: 0.08, count: 8) + [Double](repeating: 1, count: 8))
        XCTAssertEqual(ring(0.125)[0], 0.5, accuracy: 1e-9)                              // the top one fades first
        XCTAssertEqual(ring(0.125)[1], 1)
        XCTAssertEqual(ring(4), [Double](repeating: 0.08, count: 16))                    // buzzing opens
        XCTAssertEqual(ring(9), ring(4))
        // A TV that connects at the very end: nothing left to count.
        XCTAssertEqual(ReadingCountdown(opensAt: start, from: start).remaining(now: start), 0)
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
