import XCTest
@testable import BuzzardKit

/// Synth, the sound table, theme sounds, EventPlayer and Palette.
final class SoundTests: XCTestCase {
    func testEverySoundIsCleanAndTheRightLength() throws {
        // Expected lengths: the last tone's start + duration + the 50 ms the oscillator runs on.
        let classic: [String: Double] = ["open": 0.13, "left": 0.34, "joined": 0.36, "buzz": 0.40, "correct": 0.59,
                                         "wrong": 0.72, "timeout": 0.55, "early": 0.17, "daily_double": 0.99,
                                         "final": 1.35, "done": 1.45]
        for (type, seconds) in classic {
            let s = try XCTUnwrap(Sounds.render(type, player: "R"), type)
            XCTAssertEqual(Double(s.count) / Synth.rate, seconds, accuracy: 0.01, type)
            check(s, type)
        }
        for type in Sounds.types {
            for player in ["R", "G", "B", "Y", nil] {
                if let s = Sounds.render(type, player: player, theme: "christmas") { check(s, "christmas \(type)") }
            }
        }
    }

    private func check(_ s: [Float], _ name: String) {
        let peak = s.map(abs).max() ?? 0
        XCTAssertLessThanOrEqual(peak, 1, name)                  // never clips
        XCTAssertGreaterThan(peak, 0.02, name)                   // and isn't silent
        let tail = s.suffix(Int(0.01 * Synth.rate)).map(abs).max() ?? 0
        XCTAssertLessThan(tail, 0.002, name)                     // fades out: no click at the end
    }

    func testPlayersHaveTheirOwnPitch() {
        XCTAssertNotEqual(Sounds.render("buzz", player: "R"), Sounds.render("buzz", player: "Y"))
        XCTAssertEqual(Sounds.render("correct", player: "R"), Sounds.render("correct", player: "Y"))
    }

    func testThemeSounds() {
        XCTAssertNil(Sounds.render("start"))                              // classic: no start sound
        XCTAssertNotNil(Sounds.render("start", theme: "christmas"))       // sleigh bells
        XCTAssertNotEqual(Sounds.render("done", theme: "christmas"), Sounds.render("done"))
        XCTAssertEqual(Sounds.render("wrong", theme: "christmas"), Sounds.render("wrong"))   // not replaced
        XCTAssertEqual(Sounds.render("done", theme: "halloween"), Sounds.render("done"))     // unknown theme
        XCTAssertNil(Sounds.render("brand_new_event"))
        XCTAssertEqual(Sounds.render("done", theme: "christmas"), Sounds.render("done", theme: "christmas"))
    }

    func state(seq: Int, type: String = "buzz", player: String? = "G", on: Bool = true, volume: Int = 80,
               theme: String = "classic") throws -> HubState {
        let p = player.map { #","player":"\#($0)""# } ?? ""
        let json = #"{"game":{"title":"X","event":{"type":"\#(type)","seq":\#(seq)\#(p)},"settings":{"sound_on":\#(on),"volume":\#(volume)}},"theme":{"id":"\#(theme)"}}"#
        return try HubState.decode(Data(json.utf8))
    }

    func testEventPlayer() throws {
        let v80 = Float(0.8) * Float(0.8)
        var played: [EventPlayer.Play] = []
        let ep = EventPlayer { played.append($0) }
        try ep.update(state(seq: 5))                                      // connecting: silent
        XCTAssertTrue(played.isEmpty)
        try ep.update(state(seq: 5))                                      // same event again
        XCTAssertTrue(played.isEmpty)
        try ep.update(state(seq: 6, type: "correct", player: nil, theme: "christmas"))
        XCTAssertEqual(played, [.init(type: "correct", player: nil, theme: "christmas", volume: v80)])
        try ep.update(state(seq: 6))
        XCTAssertEqual(played.count, 1)                                   // each seq once
        try ep.update(state(seq: 7, on: false))                           // sound off
        XCTAssertEqual(played.count, 1)
        ep.reset()                                                        // reconnected
        try ep.update(state(seq: 9))
        XCTAssertEqual(played.count, 1)
        try ep.update(state(seq: 10, player: "Y"))
        XCTAssertEqual(played.last, .init(type: "buzz", player: "Y", theme: "classic", volume: v80))
    }

    func testVolumeChangeChimes() throws {
        var played: [EventPlayer.Play] = []
        let ep = EventPlayer { played.append($0) }
        try ep.update(state(seq: 1, volume: 80))
        try ep.update(state(seq: 1, volume: 50))
        XCTAssertEqual(played, [.init(type: "correct", player: nil, theme: "classic", volume: 0.5 * 0.5)])
        try ep.update(state(seq: 1, on: false, volume: 30))               // muted: no chime
        XCTAssertEqual(played.count, 1)
    }

    func testPalette() {
        XCTAssertEqual(Palette.forTheme("christmas").gold, "#ffcf4d")
        XCTAssertEqual(Palette.forTheme("halloween").id, "classic")
        XCTAssertEqual(Palette.forTheme(nil).id, "classic")
        XCTAssertTrue(Palette.christmas.snow)
        XCTAssertFalse(Palette.classic.gifts)
        // 6 columns: alternate by column. 5 columns: a checkerboard.
        XCTAssertEqual((0..<6).map { Palette.altCell(column: $0, row: 0, columns: 6) }, [false, true, false, true, false, true])
        XCTAssertEqual(Palette.altCell(column: 0, row: 1, columns: 6), false)
        XCTAssertEqual(Palette.altCell(column: 0, row: 0, columns: 5), true)
        XCTAssertEqual(Palette.altCell(column: 0, row: 1, columns: 5), false)
    }
}
