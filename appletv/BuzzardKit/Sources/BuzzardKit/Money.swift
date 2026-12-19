import Foundation

/// Scores the way the web pages show them (`money()` in tv.html): "$1,200", "−$200" (a real
/// minus sign). Board cells and clue values are plain "$1000", like the web board.
public enum Money {
    public static func format(_ n: Int) -> String {
        let f = NumberFormatter()
        f.numberStyle = .decimal
        f.locale = Locale(identifier: "en_US")
        let digits = f.string(from: NSNumber(value: abs(n))) ?? String(abs(n))
        return (n < 0 ? "\u{2212}$" : "$") + digits
    }
}
