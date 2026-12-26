import Foundation

/// The buzz-window bar: how much of the window is left, from 1 (just opened) to 0 (closed).
/// Like tv.html: (deadline − now) / buzz_timeout_s, clamped.
public enum Countdown {
    /// Whole seconds left, as the TV shows them: "30", or "1:05" from a minute up.
    public static func clock(_ seconds: Double) -> String {
        let s = max(0, Int(seconds.rounded(.up)))
        return s < 60 ? "\(s)" : "\(s / 60):" + (s % 60 < 10 ? "0" : "") + "\(s % 60)"
    }

    public static func remaining(deadline: Date, window: TimeInterval, now: Date = Date()) -> Double {
        guard window > 0 else { return 0 }
        return min(1, max(0, deadline.timeIntervalSince(now) / window))
    }
}

/// While a clue is read aloud: the time until buzzing opens by itself, counted from when this TV
/// first saw it, as on the web. The bar and the ring both draw from one of these, so they stay
/// in step.
public struct ReadingCountdown: Equatable, Sendable {
    public var opensAt: Date
    public var from: Date

    public init(opensAt: Date, from: Date = Date()) { self.opensAt = opensAt; self.from = from }

    /// 1 when the countdown started, 0 when buzzing opens.
    public func remaining(now: Date = Date()) -> Double {
        Countdown.remaining(deadline: opensAt, window: opensAt.timeIntervalSince(from), now: now)
    }

    /// The ring during the countdown: this color, its dots going out clockwise from the top.
    public static let ringColor = "#d23bff"

    /// How bright dot `dot` of 16 is (0 at the top, clockwise), as in tv.html and lights.py.
    public static func ringOpacity(dot: Int, remaining: Double) -> Double {
        max(0.08, min(1, remaining * 16 - Double(15 - dot)))
    }
}
