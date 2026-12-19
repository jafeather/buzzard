import Foundation

/// The buzz-window bar: how much of the window is left, from 1 (just opened) to 0 (closed).
/// Like tv.html: (deadline − now) / buzz_timeout_s, clamped.
public enum Countdown {
    public static func remaining(deadline: Date, window: TimeInterval, now: Date = Date()) -> Double {
        guard window > 0 else { return 0 }
        return min(1, max(0, deadline.timeIntervalSince(now) / window))
    }
}
