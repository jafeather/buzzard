import XCTest
@testable import BuzzardKit

/// The app's own rules must do exactly what the hub's do. software/tools/rule_recordings.py played
/// random games with the hub's rules and wrote down the state after every step.
final class RecordingTests: XCTestCase {
    private final class RecordedDice: Dice {
        var left: [[Int]] = []
        func pick(_ n: Int, of count: Int) -> [Int] {
            guard let next = left.first else { XCTFail("picked at random where the hub didn't"); return Array(0..<n) }
            left.removeFirst()
            XCTAssertEqual(next.count, n)
            XCTAssertTrue(next.allSatisfy { $0 < count }, "\(next) of \(count)")
            return next
        }
    }

    func testQuizLadderFollowsTheHub() throws {
        let file = FixtureTests.dir.deletingLastPathComponent().appendingPathComponent("Recordings/ladder.json")
        let climbs = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [[String: Any]])
        XCTAssertGreaterThan(climbs.count, 5)
        for (n, c) in climbs.enumerated() {
            let data = try XCTUnwrap(c["game"] as? [String: Any]), dice = RecordedDice()
            var now = try XCTUnwrap(c["start"] as? Double)
            let g = try XCTUnwrap(LadderRules(data, id: "recorded-\(n)", timerS: c["timer"] as? Double ?? 0, seen: seen(c, data), dice: dice) { now })
            var want = try XCTUnwrap(c["first"] as? [String: Any])
            same(g, want, "climb \(n), before it starts")
            for (i, s) in try XCTUnwrap(c["steps"] as? [[String: Any]]).enumerated() {
                let what = "climb \(n), step \(i) (\(s["op"] ?? ""))"
                now = try XCTUnwrap(s["at"] as? Double)
                if let due = g.nextDue, abs(due - now) < 0.001 { now = due }        // the same moment, rounded in the file
                dice.left = s["dice"] as? [[Int]] ?? []
                var refused: String?
                do { try play(g, s) } catch { refused = error.localizedDescription }
                XCTAssertEqual(refused, s["error"] as? String, what)
                XCTAssertTrue(dice.left.isEmpty, "\(what): fewer random picks than the hub")
                XCTAssertEqual(g.nextDue ?? -1, s["due"] as? Double ?? -1, accuracy: 0.001, what)
                for k in s["gone"] as? [String] ?? [] { want[k] = nil }
                want.merge(s["changed"] as? [String: Any] ?? [:]) { $1 }
                guard same(g, want, what) else { return }
            }
        }
    }

    func testTheBoardGameFollowsTheHub() throws {
        let file = FixtureTests.dir.deletingLastPathComponent().appendingPathComponent("Recordings/board.json")
        let games = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [[String: Any]])
        XCTAssertGreaterThan(games.count, 5)
        for (n, r) in games.enumerated() {
            let dice = RecordedDice()
            dice.left = r["dice"] as? [[Int]] ?? []
            var now = 0.0
            let g = try XCTUnwrap(BoardRules(XCTUnwrap(r["game"] as? [String: Any]), id: "recorded-\(n)", finalTimerS: r["final_timer"] as? Int ?? 30,
                                             dice: dice) { now })
            for (p, ms) in r["handicaps"] as? [String: Int] ?? [:] { g.setHandicap(p, ms: ms) }
            var want = try XCTUnwrap(r["first"] as? [String: Any])
            same(g.snapshot(), want, "game \(n), before it starts")
            for (i, s) in try XCTUnwrap(r["steps"] as? [[String: Any]]).enumerated() {
                let what = "game \(n), step \(i) (\(s["op"] ?? ""))"
                now = try XCTUnwrap(s["at"] as? Double)
                var refused: String?
                do { try play(g, s) } catch { refused = error.localizedDescription }
                XCTAssertEqual(refused, s["error"] as? String, what)
                XCTAssertEqual(g.nextDue ?? -1, s["due"] as? Double ?? -1, accuracy: 0.001, what)
                want.merge(s["changed"] as? [String: Any] ?? [:]) { $1 }
                guard same(g.snapshot(), want, what) else { return }
            }
        }
    }

    private func play(_ g: BoardRules, _ s: [String: Any]) throws {
        let p = s["player"] as? String ?? "", right = s["correct"] as? Bool ?? false, amount = s["amount"] as? Int ?? 0
        switch s["op"] as? String {
        case "join": g.join(p)
        case "leave": g.join(p, false)
        case "start": g.start()
        case "select": g.select(s["category"] as! Int, s["clue"] as! Int)
        case "open": g.open()
        case "press": g.press(p, s["ts"] as! Int)
        case "resolve": g.resolve(s["ts"] as! Int)
        case "judge": g.judge(right)
        case "timeout": g.timeout()
        case "reveal": g.reveal()
        case "board": g.board()
        case "dd_wager": try g.dailyDouble(p, amount)
        case "final_wager": try g.finalWager(p, amount)
        case "final_clue": g.finalClue()
        case "final_timer": try g.finalTimer()
        case "tick": g.tick()
        case "host": g.hostButton()
        case "final_judge": try g.finalJudge(p, right)
        default: XCTFail("unknown step \(s)")
        }
    }

    private func seen(_ c: [String: Any], _ data: [String: Any]) -> [String: Double] {
        let g = LadderRules(data, id: "")!
        return Dictionary(uniqueKeysWithValues: (c["seen"] as? [String: Double] ?? [:]).map { (g.questions[Int($0)!].key, $1) })
    }

    private func play(_ g: LadderRules, _ s: [String: Any]) throws {
        switch s["op"] as? String {
        case "join": g.join(s["player"] as! String)
        case "leave": g.join(s["player"] as! String, false)
        case "start": g.start()
        case "tick": g.tick()
        case "answer": try g.answer(s["choice"] as! String)
        case "lock": try g.lock()
        case "next": try g.next()
        case "lifeline": try g.lifeline(s["lifeline"] as! String)
        case "walk_away": try g.walkAway()
        case "skip": try g.skip()
        case "accept_answer": try g.acceptAnswer()
        default: XCTFail("unknown step \(s)")
        }
    }

    @discardableResult
    private func same(_ g: LadderRules, _ want: [String: Any], _ what: String) -> Bool {
        var have = g.snapshot()
        for (k, v) in have.removeValue(forKey: "ladder") as! [String: Any] { have["ladder.\(k)"] = v }
        return same(have, want, what)
    }

    @discardableResult
    private func same(_ have: [String: Any], _ want: [String: Any], _ what: String) -> Bool {
        var ok = Set(have.keys) == Set(want.keys)
        XCTAssertEqual(Set(have.keys), Set(want.keys), what)
        for (k, v) in want.sorted(by: { $0.key < $1.key }) {
            guard let h = have[k] else { continue }
            let (a, b) = (json(h), json(v))
            XCTAssertEqual(a, b, "\(what): \(k)")
            if a != b { ok = false }
        }
        return ok
    }

    /// As text, with 30 and 30.0 the same.
    private func json(_ v: Any) -> String {
        let text = String(decoding: try! JSONSerialization.data(withJSONObject: [v], options: .sortedKeys), as: UTF8.self)
        return Double(text.dropFirst().dropLast()).map { String(format: "%.3f", $0) } ?? text
    }
}
