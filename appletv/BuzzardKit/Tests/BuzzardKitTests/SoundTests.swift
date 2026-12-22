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
                for theme in ["christmas", "newyear"] + Season.all.keys.sorted() {
                    if let s = Sounds.render(type, player: player, theme: theme) { check(s, "\(theme) \(type)") }
                }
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
        XCTAssertEqual(Sounds.render("done", theme: "groundhog"), Sounds.render("done"))     // unknown theme
        XCTAssertNil(Sounds.render("brand_new_event"))
        XCTAssertEqual(Sounds.render("done", theme: "christmas"), Sounds.render("done", theme: "christmas"))
    }

    func testNewYearSounds() throws {
        let newyear = { Sounds.render($0, player: "R", theme: "newyear") }
        for type in ["start", "open", "joined", "buzz", "correct", "daily_double", "final", "done"] {
            XCTAssertNotNil(newyear(type), type)
            XCTAssertNotEqual(newyear(type), Sounds.render(type, player: "R"), type)     // replaced
            XCTAssertEqual(newyear(type), newyear(type), type)                          // seeded: repeatable
        }
        for type in ["left", "wrong", "timeout", "early"] {
            XCTAssertEqual(newyear(type), Sounds.render(type, player: "R"), type)        // not replaced
        }
        XCTAssertNotEqual(newyear("joined"), Sounds.render("joined", player: "Y", theme: "newyear"))
        // "Auld Lang Syne": 16 beats of 0.3 s, then three fireworks, the last 0.9 s later.
        let done = Double(try XCTUnwrap(newyear("done")).count) / Synth.rate
        XCTAssertGreaterThan(done, 4.8 + 0.9 + 0.85)
        XCTAssertLessThan(done, 4.8 + 0.9 + 1.4)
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
        XCTAssertEqual(Palette.forTheme("groundhog", banner: "Hi").banner, nil)
        XCTAssertEqual(Palette.forTheme(nil).id, "classic")
        let ny = Palette.forTheme("newyear")
        XCTAssertEqual(ny.id, "newyear")
        XCTAssertEqual(ny.gold, "#ffd35a")
        XCTAssertEqual(ny.categoryText, "#120414")                        // dark on gold
        XCTAssertEqual(ny.banner, "✦  New Year's Edition  ✦")
        XCTAssertEqual(ny.bannerColor, ny.gold)
        XCTAssertTrue(ny.fireworks && ny.goldFrame && !ny.snow && !ny.gifts)
        for p in [Palette.classic, .christmas] {                          // cream lettering, as before
            XCTAssertNil(p.categoryText)
            XCTAssertFalse(p.fireworks || p.goldFrame || p.flecks)
        }
        XCTAssertNil(Palette.classic.timerStripes)
        XCTAssertNil(Palette.classic.cardStripes)
        XCTAssertTrue(Palette.christmas.snow)
        XCTAssertFalse(Palette.classic.gifts)
        // 6 columns: alternate by column. 5 columns: a checkerboard.
        XCTAssertEqual((0..<6).map { Palette.altCell(column: $0, row: 0, columns: 6) }, [false, true, false, true, false, true])
        XCTAssertEqual(Palette.altCell(column: 0, row: 1, columns: 6), false)
        XCTAssertEqual(Palette.altCell(column: 0, row: 0, columns: 5), true)
        XCTAssertEqual(Palette.altCell(column: 0, row: 1, columns: 5), false)
    }

    func testSeasons() {
        XCTAssertEqual(Set(Palette.seasons.map(\.id)), Set(Season.all.keys))
        for p in Palette.seasons {
            XCTAssertEqual(Palette.forTheme(p.id), p)
            XCTAssertEqual(p.sky.count, 2, p.id)                          // one move per picture
            XCTAssertNotNil(p.frame, p.id)
            XCTAssertNotNil(p.trim, p.id)
            for type in ["start", "open", "joined", "buzz", "correct", "daily_double", "final", "done"] {
                XCTAssertNotNil(Sounds.render(type, player: "R", theme: p.id), "\(p.id) \(type)")
                XCTAssertNotEqual(Sounds.render(type, player: "R", theme: p.id), Sounds.render(type, player: "R"), "\(p.id) \(type)")
            }
            XCTAssertEqual(Sounds.render("wrong", theme: p.id), Sounds.render("wrong"))
        }
        let emma = Palette.forTheme("birthday", banner: "Happy Birthday, Emma!")
        XCTAssertEqual(emma.banner, "Happy Birthday, Emma!")
        XCTAssertNotEqual(emma, Palette.forTheme("birthday"))             // so the title screen updates
        XCTAssertEqual(Season.hz("A4"), 440, accuracy: 0.01)
        XCTAssertEqual(Season.hz("C5"), 523.25, accuracy: 0.01)
        XCTAssertEqual(Season.hz("Bb4"), Season.hz("A4") * pow(2, 1.0 / 12), accuracy: 0.01)
    }

    func testSeasonSky() {
        let moves: [SeasonSky.Move] = [.fly, .rise, .fall]
        XCTAssertEqual(SeasonSky.sprites(moves, at: 12.5, title: true), SeasonSky.sprites(moves, at: 12.5, title: true))
        XCTAssertEqual(SeasonSky.sprites([], at: 1, title: true), [])
        for i in 0..<3000 {
            let title = SeasonSky.sprites(moves, at: Double(i) / 10, title: true)
            let play = SeasonSky.sprites(moves, at: Double(i) / 10, title: false)
            XCTAssertTrue(title.count == 16 && play.count == 7)
            for s in title + play {
                XCTAssertTrue((-100...2020).contains(s.x) && (-65...1145).contains(s.y) && (0...1).contains(s.opacity))
            }
            for s in title where (s.x < 560 || s.x > 1110) && s.y > 790 && s.y < 1000 {
                XCTAssertEqual(s.opacity, 0, "over the QR code")
            }
            XCTAssertTrue(play.allSatisfy { $0.opacity <= 0.5 })          // faint, so words stay readable
        }
        XCTAssertEqual(SeasonSky.burst(pictures: 2, age: 0.5).count, 28)
        XCTAssertEqual(SeasonSky.burst(pictures: 2, age: SeasonSky.burstLife), [])
    }

    func testNewYearSky() {
        XCTAssertEqual(NewYearSky.confetti(at: 12.5), NewYearSky.confetti(at: 12.5))
        var burstsOften = 0, burstsInPlay = 0
        for i in 0..<3000 {                                               // 100 s at 30 fps
            let t = Double(i) / 30
            for c in NewYearSky.confetti(at: t) {
                XCTAssertTrue((-20...1100).contains(c.y) && NewYearSky.colors.indices.contains(c.color))
            }
            let often = NewYearSky.sparks(at: t, often: true), play = NewYearSky.sparks(at: t, often: false)
            burstsOften += often.isEmpty ? 0 : 1
            burstsInPlay += play.isEmpty ? 0 : 1
            for s in often + play {
                XCTAssertTrue(s.opacity > 0 && s.opacity <= 1)
                XCTAssertFalse((800...1120).contains(s.x), "over the middle")
            }
        }
        XCTAssertGreaterThan(burstsOften, 2000)                           // nearly always one in the air
        XCTAssertTrue((250...500).contains(burstsInPlay))                 // about 1.25 s in every 10
    }
}
