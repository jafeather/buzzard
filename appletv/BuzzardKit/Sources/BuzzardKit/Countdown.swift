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
