import Foundation

// Multi-round games (software/buzzard/match.py): several boards in a row, a different player
// hosting each one, and the scores carry on. A round is played like any other board.

/// The multi-round game that the board on the TV is a round of (`game.match`).
public struct MatchState: Decodable, Equatable, Sendable {
    public struct Host: Decodable, Equatable, Sendable {
        public var player: String?          // nil: somebody without a buzzer
        public var name: String             // may be empty: then nobody has to know

        /// "Emma hosts"
        public var text: String { name.isEmpty ? "someone without a buzzer hosts" : "\(name) hosts" }
    }

    public struct Round: Decodable, Equatable, Sendable {
        public var round: Int
        public var gameID: String
        public var host: Host

        enum CodingKeys: String, CodingKey { case round, host, gameID = "game_id" }
    }

    public var id: String
    public var title: String
    public var round: Int                   // from 1
    public var rounds: Int
    public var last: Bool
    public var host: Host
    public var nextHost: Host?              // nil in the last round
    public var plan: [Round]

    enum CodingKeys: String, CodingKey { case id, title, round, rounds, last, host, plan, nextHost = "next_host" }

    public var roundText: String { "Round \(round) of \(rounds)" }
    /// Once this round is over; nil when it's the last one, so the whole game is.
    public var overText: String? { last ? nil : "\(roundText) is over" }
    /// "Family night · Round 2 of 3 · Emma hosts", for the players.
    public var titleLine: String { "\(title) · \(roundText)" + (host.name.isEmpty ? "" : " · \(host.text)") }
    /// "Round 3 is next: Dad hosts"
    public var nextText: String? {
        nextHost.map { "Round \(round + 1) is next" + ($0.name.isEmpty ? "" : ": \($0.text)") }
    }
    /// The board of the next round.
    public var nextGame: String? { plan.first { $0.round == round + 1 }?.gameID }

    /// The host's screens show the answers. So when a later round has another host, they stay covered
    /// until that person has the phone and says so; this names the round and host they said it for.
    /// Nil: no need to ask.
    public var handOver: String? { round > 1 ? "\(id)/\(round)/\(host.player ?? host.name)" : nil }
}

/// A new multi-round game being put together from boards in the library.
public struct MatchDraft: Equatable, Sendable, Identifiable {
    public let id = UUID()

    public struct Round: Equatable, Sendable {
        public var game: String
        /// A player's name, "none" (somebody without a buzzer), or empty: the players take turns.
        public var host = ""
    }

    public enum Finals: String, CaseIterable, Sendable { case each, last, none }

    /// As in match.py.
    public static let counts = 2...4

    public var title = ""
    public var finals = Finals.each
    public private(set) var rounds: [Round] = []
    /// The boards to choose from, in the library's order.
    public let boards: [GameInfo]
    /// Those, the ones never played first and the last played last: a new round gets the first free one.
    private let fresh: [String]

    /// Nil when there aren't enough boards. Starts with a round for each player with a real name.
    public init?(games: [GameInfo], players: [Player]) {
        boards = games.filter { $0.gameType == "jeopardy" && !$0.archived }
        guard boards.count >= Self.counts.lowerBound else { return nil }
        fresh = boards.enumerated().sorted {
            let (a, b) = ($0.element.playedAt ?? .distantPast, $1.element.playedAt ?? .distantPast)
            return a == b ? $0.offset < $1.offset : a < b
        }.map(\.element.id)
        let named = players.filter { !["Red", "Green", "Blue", "Yellow"].contains($0.name) }.count
        setCount(named > 1 ? named : Self.counts.upperBound)
    }

    /// The most rounds there are boards for.
    public var most: Int { min(Self.counts.upperBound, boards.count) }

    public mutating func setCount(_ n: Int) {
        let n = min(max(n, Self.counts.lowerBound), most)
        rounds.removeLast(max(0, rounds.count - n))
        while rounds.count < n, let free = fresh.first(where: { id in !rounds.contains { $0.game == id } }) {
            rounds.append(Round(game: free))
        }
    }

    /// Every round needs its own board: one that another round had is swapped with it.
    public mutating func setGame(_ game: String, round i: Int) {
        if let other = rounds.firstIndex(where: { $0.game == game }) { rounds[other].game = rounds[i].game }
        rounds[i].game = game
    }

    public mutating func setHost(_ host: String, round i: Int) { rounds[i].host = host }

    var json: JSONValue {
        let name = title.trimmingCharacters(in: .whitespacesAndNewlines)
        return .object([
            "game_type": "match", "title": .string(name.isEmpty ? "Multi-round game" : name), "finals": .string(finals.rawValue),
            "rounds": .array(rounds.map { r in
                .object(r.host.isEmpty ? ["game_id": .string(r.game)] : ["game_id": .string(r.game), "host": .string(r.host)])
            }),
        ])
    }
}
