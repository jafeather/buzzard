import Foundation

/// Who buzzed when on the clue in play (`players[].buzz`, software/buzzard/buzz_log.py).
public struct Buzz: Decodable, Equatable, Sendable {
    public var first: Bool
    /// Behind the winning press; nil without a press that counted.
    public var behindMs: Double?
    /// Pressed while the clue was still being read.
    public var early: Bool
    /// Pressed again before the penalty for that was over.
    public var lockedOut: Bool

    enum CodingKeys: String, CodingKey { case first, early, behindMs = "behind_ms", lockedOut = "locked_out" }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        first = (try? c.decode(Bool.self, forKey: .first)) ?? false
        behindMs = try? c.decode(Double.self, forKey: .behindMs)
        early = (try? c.decode(Bool.self, forKey: .early)) ?? false
        lockedOut = (try? c.decode(Bool.self, forKey: .lockedOut)) ?? false
    }

    public struct Tag: Equatable, Sendable {
        public enum Kind: Sendable { case first, behind, foul }
        public var text: String
        public var kind: Kind
    }

    /// What hangs on the player's card, as tv.html's buzzTags().
    public var tags: [Tag] {
        var out: [Tag] = []
        if early || lockedOut {
            out.append(Tag(text: behindMs != nil ? "EARLY" : lockedOut ? "LOCKED OUT" : "TOO EARLY", kind: .foul))
        }
        if first { out.append(Tag(text: "1ST", kind: .first)) }
        else if let behindMs { out.append(Tag(text: "+" + Self.ms(behindMs), kind: .behind)) }
        return out
    }

    /// "8.4 ms", "84 ms".
    public static func ms(_ n: Double) -> String {
        (abs(n) < 10 ? String(format: "%.1f", n) : String(Int(n.rounded()))) + " ms"
    }
}

/// The buzzer test, while it's on the TV (`buzz_test`, software/buzzard/fairness.py): a countdown,
/// everyone presses at GO, then who was first and how far behind the others were.
public struct BuzzTest: Decodable, Equatable, Sendable {
    public enum Phase: String, Decodable, Sendable { case ready, countdown, open, result }

    public struct Total: Decodable, Equatable, Sendable {
        public var rounds: Int
        public var wins: Int
        public var behindMs: Double?
        public var lateMs: Double?

        enum CodingKeys: String, CodingKey { case rounds, wins, behindMs = "behind_ms", lateMs = "late_ms" }
    }

    public struct Entry: Decodable, Equatable, Sendable, Identifiable {
        public var id: String
        public var name: String
        public var color: String
        public var avatar: String?
        public var place: Int?
        public var behindMs: Double?
        public var afterGoMs: Double?
        public var earlyMs: Double?
        public var total: Total

        enum CodingKeys: String, CodingKey {
            case id, name, color, avatar, place, total
            case behindMs = "behind_ms", afterGoMs = "after_go_ms", earlyMs = "early_ms"
        }

        /// "FIRST", "+84 ms", "TOO EARLY" or "no press", and the small line under it.
        public var result: String {
            if let place { return place == 1 ? "FIRST" : "+" + Buzz.ms(behindMs ?? 0) }
            return earlyMs != nil ? "TOO EARLY" : "no press"
        }
        public var detail: String {
            if let earlyMs { return Buzz.ms(earlyMs) + " before GO" }
            return afterGoMs.map { Buzz.ms($0) + " after GO" } ?? ""
        }
        /// "2 wins" and "usually +84 ms", over all the rounds.
        public var wins: String {
            total.rounds == 0 && total.wins == 0 ? "" : "\(total.wins) win\(total.wins == 1 ? "" : "s")"
        }
        public var usually: String {
            guard let b = total.behindMs else { return "" }
            return b == 0 ? "usually first" : "usually +" + Buzz.ms(b)
        }
    }

    public struct Verdict: Decodable, Equatable, Sendable {
        public var kind: String         // more, even or slow
        public var slow: [String]
        public var roundsLeft: Int

        enum CodingKeys: String, CodingKey { case kind, slow, roundsLeft = "rounds_left" }
    }

    public var phase: Phase
    public var round: Int
    public var countS: Int
    /// Unix times on the hub's clock. Only their difference counts, so this device's clock doesn't.
    public var now: Double
    public var goAt: Double?
    public var winner: String?
    public var players: [Entry]
    public var verdict: Verdict

    enum CodingKeys: String, CodingKey { case phase, round, now, winner, players, verdict, countS = "count_s", goAt = "go_at" }

    public var running: Bool { phase == .countdown || phase == .open }
    /// Seconds from when the hub sent this until GO.
    public var untilGo: TimeInterval { (goAt ?? now) - now }

    /// The number to show with `left` seconds to go: 3, 2, 1, then 0 for GO.
    public func count(left: TimeInterval) -> Int { max(0, min(countS, Int(left.rounded(.up)))) }

    /// First to last, then whoever didn't get a place.
    public var ranked: [Entry] {
        players.enumerated().sorted { ($0.element.place ?? 9, $0.offset) < ($1.element.place ?? 9, $1.offset) }.map(\.element)
    }

    /// The longest bar: the last press, but small gaps don't fill the screen.
    public var barScale: Double { max(50, players.compactMap(\.behindMs).max() ?? 0) }

    public var headline: String {
        if let w = players.first(where: { $0.id == winner }) { return "\(w.name) wins!" }
        return players.contains { $0.earlyMs != nil } ? "Too early!" : "Nobody pressed"
    }

    /// What the rounds so far say, as buzz-test.js's verdictText().
    public var verdictText: String {
        switch verdict.kind {
        case "slow":
            let slow = verdict.slow.compactMap { id in players.first { $0.id == id } }
                .map { "\($0.name) is usually \(Buzz.ms($0.total.lateMs ?? 0)) behind the others" }
            let list = slow.count < 2 ? slow.joined() : slow.dropLast().joined(separator: ", ") + " and " + slow.last!
            return "\(list). Swap buttons and test again to see why."
        case "even":
            return "Looks fair: no button keeps coming in late."
        default:
            return "\(verdict.roundsLeft) more round\(verdict.roundsLeft == 1 ? "" : "s") to tell if a button is slow"
        }
    }
}
