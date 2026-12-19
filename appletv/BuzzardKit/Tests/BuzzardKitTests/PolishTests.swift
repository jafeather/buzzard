import XCTest
@testable import BuzzardKit

/// Latency and ReconnectPolicy.
final class PolishTests: XCTestCase {
    func testLatency() {
        var l = Latency()
        XCTAssertNil(l.median)
        for ms in [30, 10, 20, 40, 50, 60, 70, 80, 90, 500] { l.add(Double(ms) / 1000) }
        XCTAssertEqual(l.median, 0.05)
        XCTAssertEqual(l.p95, 0.5)
        for _ in 0..<200 { l.add(0.02) }
        XCTAssertEqual(l.samples.count, 100)                  // only the latest
        XCTAssertEqual(l.p95, 0.02)
    }

    func testOfferThePickerAfterThreeFailures() {
        var p = ReconnectPolicy()
        p.failed(); p.failed()
        XCTAssertFalse(p.offerPicker)
        p.failed()
        XCTAssertTrue(p.offerPicker)
        p.connected()
        XCTAssertFalse(p.offerPicker)
    }

    func testFollowTheHubToItsNewAddress() {
        let old = URL(string: "http://192.168.1.20:80")!, new = URL(string: "http://192.168.1.31:80")!
        let found: [(id: String?, url: URL?)] = [("other", URL(string: "http://192.168.1.9")!), ("abc", new)]
        XCTAssertEqual(ReconnectPolicy.moved(id: "abc", current: old, found: found), new)
        XCTAssertNil(ReconnectPolicy.moved(id: "abc", current: new, found: found))       // same place
        XCTAssertNil(ReconnectPolicy.moved(id: nil, current: old, found: found))         // typed by hand
        XCTAssertNil(ReconnectPolicy.moved(id: "gone", current: old, found: found))
        XCTAssertNil(ReconnectPolicy.moved(id: "abc", current: old, found: [("abc", nil)]))  // not resolved
    }
}
