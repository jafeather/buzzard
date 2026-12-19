import Foundation

/// Network round trips to the hub (WebSocket pings), for the debug overlay. The state carries
/// no hub timestamp, so this measures the connection, not the hub; a state reaches the TV in
/// about half a round trip. Keeps the last 100.
public struct Latency: Sendable, Equatable {
    public private(set) var samples: [TimeInterval] = []
    public init() {}

    public mutating func add(_ rtt: TimeInterval) {
        samples.append(rtt)
        if samples.count > 100 { samples.removeFirst(samples.count - 100) }
    }

    public var median: TimeInterval? { quantile(0.5) }
    public var p95: TimeInterval? { quantile(0.95) }

    /// Nearest-rank quantile.
    func quantile(_ q: Double) -> TimeInterval? {
        guard !samples.isEmpty else { return nil }
        let sorted = samples.sorted()
        let rank = Int((q * Double(sorted.count)).rounded(.up))
        return sorted[max(0, min(sorted.count - 1, rank - 1))]
    }
}
