import XCTest
@testable import BuzzardKit

/// The startup intro's pictures and music.
final class IntroTests: XCTestCase {
    private let screens = [(3840, 2160), (1920, 1080), (2360, 1640), (1640, 2360), (1179, 2556), (2556, 1179), (750, 1334), (640, 1640)]

    func testSizeCoversEveryScreenInWholePixels() {
        XCTAssertEqual(Intro.size(screenWidth: 3840, screenHeight: 2160).scale, 10)
        XCTAssertEqual(Intro.size(screenWidth: 1920, screenHeight: 1080).width, 384)
        for (w, h) in screens + [(100, 100), (0, 0)] {
            let s = Intro.size(screenWidth: w, screenHeight: h)
            XCTAssertGreaterThanOrEqual(s.width * s.scale, w)
            XCTAssertGreaterThanOrEqual(s.height * s.scale, h)
            XCTAssertLessThan(s.width * s.scale, w + s.scale)
            XCTAssertGreaterThanOrEqual(s.scale, 1)
        }
    }

    func testItCoversTheAppUntilItBreaksUpAndIsThenGone() throws {
        for (tl, press) in [(Intro.Timeline.full, true), (.short, false)] {
            let intro = try XCTUnwrap(Intro(tl, press: press), "intro.sprites is missing or damaged")
            for (w, h) in screens {
                let s = Intro.size(screenWidth: w, screenHeight: h)
                let see = { (t: Double) in intro.frame(at: t, width: s.width, height: s.height).pixels }
                for t in [0, 0.5, tl.drop, tl.land, tl.land + 0.1, tl.letters[3], tl.shine + 0.1, tl.leave] {
                    XCTAssertTrue(see(t).allSatisfy { $0 >> 24 == 0xff }, "see-through at \(t) on \(w)x\(h)")
                }
                XCTAssertTrue(see(tl.leave + (tl.end - tl.leave) / 2).contains(0))
                XCTAssertTrue(see(tl.end).allSatisfy { $0 == 0 }, "still there at the end on \(w)x\(h)")
            }
            // Sizes and times nobody should ask for.
            for t in [-1, tl.end + 5] { XCTAssertEqual(intro.frame(at: t, width: 1, height: 1).pixels.count, 1) }
            XCTAssertEqual(intro.frame(at: 1, width: 0, height: 0).pixels, [])
        }
    }

    func testTimesAreInOrder() {
        for tl in [Intro.Timeline.full, .short] {
            let order = tl.buttons + [tl.drop, tl.land] + tl.letters + [tl.shine, tl.leave, tl.end]
            XCTAssertEqual(order, order.sorted())
            XCTAssertEqual(tl.letters.count, 7)
        }
        XCTAssertLessThan(Intro.Timeline.short.end, 3)
    }

    func testDamagedPicturesAreRefused() {
        XCTAssertNil(Intro.read([]))
        XCTAssertNil(Intro.read(Array("BZS1".utf8) + [1]))
        XCTAssertNil(Intro.read(Array("BZS1".utf8) + [1, 9, 9, 9, 1, 1, 65, 0, 2, 0, 2, 1, 1]))          // cut short
        XCTAssertNil(Intro.read(Array("BZS1".utf8) + [1, 9, 9, 9, 1, 1, 65, 0, 1, 0, 1, 2]))             // no such color
        XCTAssertEqual(Intro.read(Array("BZS1".utf8) + [1, 1, 2, 3, 1, 1, 65, 0, 2, 0, 1, 0, 1])?["A"]?.pixels, [0, 0xff03_0201])
    }

    func testMusicFitsThePictures() {
        for tl in [Intro.Timeline.full, .short] {
            let s = Sounds.intro(tl)
            XCTAssertEqual(s, Sounds.intro(tl))
            XCTAssertLessThanOrEqual(Double(s.count) / Synth.rate, tl.end)
            XCTAssertGreaterThan(Double(s.count) / Synth.rate, tl.leave)
            XCTAssertLessThanOrEqual(s.map(abs).max() ?? 9, 1)
            XCTAssertLessThan(s.suffix(400).map(abs).max() ?? 9, 0.003)
            // The landing is louder than the moment before it.
            let loud = { (t: Double) in s[Int(t * Synth.rate)..<Int((t + 0.05) * Synth.rate)].map(abs).max() ?? 0 }
            XCTAssertGreaterThan(loud(tl.land), loud(tl.land - 0.06) * 1.5)
        }
    }

    func testWav() {
        let d = [UInt8](Synth.wav([0, 1, -1], volume: 0.5))
        XCTAssertEqual(d.count, 44 + 6)
        XCTAssertEqual(Array(d[0..<4]), Array("RIFF".utf8))
        XCTAssertEqual(Array(d[44...]), [0, 0, 0xff, 0x3f, 0x01, 0xc0])
    }
}
