import BuzzardKit
import SwiftUI

/// The teal line above a clue ("SPACE · $200"), the clue in big capitals, and an optional
/// gold line below. Also the two Final screens.
struct OverlayText<Extra: View>: View {
    @Environment(\.colors) private var t
    let top: String
    let text: String
    var below: String?
    @ViewBuilder var extra: Extra

    var body: some View {
        VStack(spacing: 0) {
            Text(top.uppercased()).font(.display(32)).tracking(3.8).foregroundStyle(t.zap)
                .padding(.bottom, 32)
            Text(text.uppercased())
                .font(.display(69)).lineSpacing(10).foregroundStyle(t.cream).inkShadow(5)
                .multilineTextAlignment(.center)
                .lineLimit(5).minimumScaleFactor(0.5)
                .frame(maxWidth: 1570)
            if let below {
                Text(below).font(.display(54)).foregroundStyle(t.gold).inkShadow()
                    .multilineTextAlignment(.center).padding(.top, 43)
                    .transition(.popIn)
            }
            extra
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

extension OverlayText where Extra == EmptyView {
    init(top: String, text: String, below: String? = nil) {
        self.init(top: top, text: text, below: below) { EmptyView() }
    }
}

/// A clue from reading to the reveal: the countdown bar while buzzers are open, the answering
/// player's name in their color, then the response (only once `Screen` has one).
struct ClueView: View {
    @Environment(\.colors) private var t
    let category: String
    let value: Int
    let dailyDouble: Bool
    let text: String
    let open: Bool
    let deadline: Date?
    let answering: Player?
    let response: String?
    let window: TimeInterval
    /// Read aloud: buzzing opens by itself when the reading countdown ends, then BUZZ NOW!
    var countdown: ReadingCountdown? = nil
    var buzzNow = false

    var body: some View {
        let top = dailyDouble ? "\(category) · Daily Double · $\(value)" : "\(category) · $\(value)"
        OverlayText(top: top, text: text, below: response) {
            if open && buzzNow && answering == nil {
                Text("BUZZ NOW!").font(.display(76)).foregroundStyle(t.gold)
                    .shadow(color: .black.opacity(0.5), radius: 20)
                    .padding(.top, 32)
                    .transition(.scale(scale: 0.6).combined(with: .opacity))
            }
            if let p = answering {
                HStack(spacing: 30) {
                    if p.avatar != nil { Avatar(path: p.avatar, color: p.color, size: 130, border: 6, borderColor: .ink) }
                    Text(p.name).font(.display(58)).foregroundStyle(textOn(p.color))
                }
                .padding(.horizontal, 77).padding(.vertical, p.avatar == nil ? 13 : 2)
                .background(Color(hex: p.color), in: RoundedRectangle(cornerRadius: 17))
                .overlay(RoundedRectangle(cornerRadius: 17).strokeBorder(Color.ink, lineWidth: 5))
                .background(RoundedRectangle(cornerRadius: 17).fill(Color.ink).offset(y: 8))
                .shadow(color: Color(hex: p.color).opacity(0.8), radius: 40)
                .padding(.top, 43)
                .transition(.popIn)
            }
        }
        .animation(.easeOut(duration: 0.6), value: open && buzzNow)
        .animation(.spring(response: 0.35, dampingFraction: 0.8), value: answering?.id)
        .animation(.spring(response: 0.35, dampingFraction: 0.8), value: response)
        .overlay(alignment: .bottom) {
            if open, let deadline {
                CountdownBar(deadline: deadline, window: window)
            } else if let countdown {
                ReadingBar(countdown: countdown)
            }
        }
    }
}

/// The final clue, and the time left to write the answer down: dimmed until the clue has been read.
struct FinalClueView: View {
    @Environment(\.colors) private var t
    let category: String
    let text: String
    let timer: Final.Timer
    let seconds: Int
    let deadline: Date?

    var body: some View {
        OverlayText(top: "Final round · \(category)", text: text, below: timer == .up ? "Time's up! Pens down" : nil) {
            if let deadline {
                TimelineView(.periodic(from: deadline.addingTimeInterval(-Double(seconds)), by: 0.25)) { tl in
                    let left = min(Double(seconds), deadline.timeIntervalSince(tl.date))
                    number(Countdown.clock(left), left <= 5 ? t.coral : t.gold)
                }
            } else if timer == .ready {
                number(Countdown.clock(Double(seconds)), t.gold).opacity(0.45)
            }
        }
        .animation(.spring(response: 0.35, dampingFraction: 0.8), value: timer)
        .overlay(alignment: .bottom) {
            if let deadline { CountdownBar(deadline: deadline, window: Double(seconds)) }
        }
    }

    private func number(_ s: String, _ color: Color) -> some View {
        Text(s).font(.display(140)).monospacedDigit().foregroundStyle(color).inkShadow(5).padding(.top, 32)
            .accessibilityIdentifier("final-seconds")
    }
}

/// The buzz window (or a quiz ladder's or the final's timer) running out: full width when it opens, nothing
/// when it closes.
struct CountdownBar: View {
    @Environment(\.colors) private var t
    let deadline: Date
    let window: TimeInterval

    var body: some View {
        TimelineView(.animation) { tl in
            let left = Countdown.remaining(deadline: deadline, window: window, now: tl.date)
            GeometryReader { geo in
                Group {
                    if let stripes = t.palette.timerStripes {
                        Stripes(colors: stripes)
                    } else {
                        LinearGradient(colors: [t.zap, t.gold, t.coral], startPoint: .leading, endPoint: .trailing)
                    }
                }
                .frame(width: geo.size.width * left)
                .clipShape(Capsule())
            }
            .frame(height: 15)
        }
    }
}

/// While a clue is read aloud: empties as the reading goes, then buzzing opens by itself.
private struct ReadingBar: View {
    @Environment(\.colors) private var t
    let countdown: ReadingCountdown

    var body: some View {
        TimelineView(.animation) { tl in
            let left = countdown.remaining(now: tl.date)
            GeometryReader { geo in
                LinearGradient(colors: [t.gold, t.zap], startPoint: .leading, endPoint: .trailing)
                    .frame(width: geo.size.width * left)
                    .clipShape(Capsule())
            }
            .frame(height: 15)
        }
    }
}

struct DailyDoubleView: View {
    @Environment(\.colors) private var t
    @Environment(\.touch) private var touch
    let category: String
    let player: Player?
    @State private var shown = false

    var body: some View {
        VStack(spacing: 0) {
            Text(category.uppercased()).font(.display(32)).tracking(3.8).foregroundStyle(t.zap)
                .padding(.bottom, 20)
            ThemeImage(kind: .mascot).frame(height: 300)
                .shadow(color: .black.opacity(0.4), radius: 0, y: 11)
            Text("DAILY DOUBLE").font(.display(140)).foregroundStyle(t.gold).inkOutline(5, drop: 8)
                .rotationEffect(.degrees(shown ? 0 : -12)).scaleEffect(shown ? 1 : 0.3)
            Text(player.map { "\($0.name), make your wager" } ?? (touch == nil ? "Host: choose who plays" : "Who picked it?"))
                .font(.display(54)).foregroundStyle(t.gold).inkShadow().padding(.top, 30)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .onAppear { withAnimation(.easeOut(duration: 0.7)) { shown = true } }
    }
}

extension AnyTransition {
    /// The web's pop-in: up from a little below, a little small.
    static var popIn: AnyTransition {
        .opacity.combined(with: .scale(scale: 0.96)).combined(with: .offset(y: 16))
    }
}

#if DEBUG
private struct FixturePreview: View {
    let name: String
    var body: some View {
        ZStack {
            StageBackground()
            if let s = Fixtures.load(name) {
                TVView(frame: TVFrame.from(s))
            }
        }
    }
}

#Preview("Reading (04)") { FixturePreview(name: "reading") }
#Preview("Open, countdown (05)") { FixturePreview(name: "open") }
#Preview("Answering (06)") { FixturePreview(name: "answering") }
#Preview("After a wrong answer (07)") { FixturePreview(name: "after-wrong") }
#Preview("Reveal (08)") { FixturePreview(name: "reveal") }
#Preview("Daily Double (09)") { FixturePreview(name: "daily-double") }
#Preview("Daily Double clue (10)") { FixturePreview(name: "daily-double-clue") }
#Preview("Daily Double correct (11)") { FixturePreview(name: "daily-double-correct") }
#Preview("Final category (12)") { FixturePreview(name: "final-wager") }
#Preview("Final clue (13)") { FixturePreview(name: "final-clue") }
#Preview("Final timer (14)") { FixturePreview(name: "final-timer") }
#endif
