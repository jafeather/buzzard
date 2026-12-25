import BuzzardKit
import SwiftUI

// The quiz ladder's screens, laid out like static/ladder-tv.js: a question with four answers and
// the money ladder, the lifeline menu, and the end of a climb. What may be shown is decided in
// BuzzardKit (LadderQuestion); these only draw it.

struct LadderView: View {
    @Environment(\.colors) private var t
    let q: LadderQuestion

    var body: some View {
        HStack(spacing: 44) {
            VStack(spacing: 0) {
                topRow
                questionText.frame(maxWidth: .infinity, maxHeight: .infinity)
                AnswerGrid {
                    ForEach(q.answers) { a in
                        AnswerButton(answer: a)
                            .tappable([.plain, .faded].contains(a.look) ? .answer(a.id) : nil, id: "answer-\(a.id)", label: "\(a.id), \(a.text)")
                    }
                }
                PromptLine(prompt: q.prompt, deadline: q.deadline)
                    .frame(height: 92)
            }
            MoneyLadder(rungs: q.rungs).frame(width: 350)
        }
        .padding(.bottom, 24)                              // the countdown bar's place
        .opacity(q.menu ? 0 : 1)                           // the menu's dimmed choices are see-through
        .overlay(alignment: .bottom) {
            if let deadline = q.deadline {
                CountdownBar(deadline: deadline, window: q.window)
            }
        }
        .overlay {
            if q.menu { LifelineMenu(q: q).transition(.opacity) }
        }
        .animation(.easeOut(duration: 0.25), value: q.menu)
        .animation(.easeOut(duration: 0.2), value: q.answers)
    }

    private var topRow: some View {
        HStack(spacing: 18) {
            ForEach(q.lifelines) { l in
                Text(l.name).font(.display(26)).strikethrough(!l.usable)
                    .foregroundStyle(l.usable ? t.cream : t.muted.opacity(0.7))
                    .padding(.horizontal, 28).frame(height: 62)
                    .background(l.usable ? t.wing : t.usedCell, in: Capsule())
                    .overlay(Capsule().strokeBorder(Color.ink, lineWidth: 4))
                    .tappable(l.usable ? .lifeline(l.id) : nil, id: "lifeline-\(l.id)", label: l.name)
            }
            Spacer()
            if let p = q.seat {
                Avatar(path: p.avatar, color: p.color, size: 58)
                Text(p.name).font(.display(32)).foregroundStyle(t.cream).lineLimit(1)
            }
        }
        .frame(height: 64)
    }

    private var questionText: some View {
        VStack(spacing: 18) {
            Text(q.text).font(.display(q.text.count > 90 ? 52 : 64)).lineSpacing(6)
                .foregroundStyle(t.cream).inkShadow(5)
                .multilineTextAlignment(.center).lineLimit(4).minimumScaleFactor(0.6)
            if let note = q.note {
                Text(note).font(.body(30)).foregroundStyle(t.soft)
                    .multilineTextAlignment(.center).lineLimit(3).minimumScaleFactor(0.8)
                    .frame(maxWidth: 1100)
                    .transition(.popIn)
            }
        }
        .padding(.horizontal, 30)
    }
}

/// Two by two, like the four-button controller: A B over C D.
private struct AnswerGrid<Content: View>: View {
    @ViewBuilder var content: Content

    var body: some View {
        LazyVGrid(columns: [GridItem(.flexible(), spacing: 34), GridItem(.flexible(), spacing: 34)], spacing: 26) {
            content
        }
    }
}

/// The rounded color block behind an answer or a menu choice, with its letter.
private struct LetterCard<Content: View>: View {
    let letter: String
    let color: Color
    var height: CGFloat = 144
    @ViewBuilder var content: Content

    var body: some View {
        HStack(spacing: 24) {
            Text(letter).font(.display(44)).foregroundStyle(.white)
                .frame(width: 80, height: 80).background(Color.ink, in: Circle())
            content.frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.horizontal, 26)
        .frame(height: height)
        .background(color, in: RoundedRectangle(cornerRadius: 22))
        .overlay(RoundedRectangle(cornerRadius: 22).strokeBorder(Color.ink, lineWidth: 5))
        .background(RoundedRectangle(cornerRadius: 22).fill(Color.ink).offset(y: 9))
    }
}

private func answerText(_ letter: String) -> Color { letter == "D" ? .ink : .white }

private struct AnswerButton: View {
    @Environment(\.colors) private var t
    let answer: LadderQuestion.Answer
    @State private var pulse = false

    var body: some View {
        let look = answer.look
        LetterCard(letter: answer.id, color: look == .gone ? t.usedCell : Color(hex: answer.color)) {
            HStack {
                Text(answer.text).font(.display(answer.text.count > 24 ? 34 : answer.text.count > 15 ? 39 : 45))
                    .foregroundStyle(answerText(answer.id)).lineLimit(2).minimumScaleFactor(0.6)
                Spacer(minLength: 0)
                if look == .right || look == .wrong {
                    Text(look == .right ? "✓" : "✗").font(.system(size: 60, weight: .heavy)).foregroundStyle(answerText(answer.id))
                }
            }
        }
        .background {                                      // behind the card, so its color stays true
            if look == .right {
                RoundedRectangle(cornerRadius: 40).fill(t.gold.opacity(0.75)).padding(-26).blur(radius: 26)
            }
        }
        .overlay {
            if let outline {
                RoundedRectangle(cornerRadius: 30).strokeBorder(outline, lineWidth: 9).padding(-14)
                    .opacity(look == .locked && pulse ? 0.35 : 1)
            }
        }
        .opacity(look == .hidden ? 0 : look == .faded ? 0.28 : look == .gone ? 0.45 : 1)
        .scaleEffect(look == .hidden ? 0.96 : look == .chosen || look == .locked ? 1.02 : 1)
        .onChange(of: look == .locked, initial: true) { _, locked in
            pulse = false
            if locked { withAnimation(.easeInOut(duration: 0.5).repeatForever()) { pulse = true } }
        }
    }

    private var outline: Color? {
        switch answer.look {
        case .chosen, .locked, .wrong: .white
        case .right: t.gold
        default: nil
        }
    }
}

/// The line under the answers, with the seconds left when there's a countdown.
private struct PromptLine: View {
    @Environment(\.colors) private var t
    @Environment(\.touch) private var touch
    @Environment(\.noButtons) private var noButtons
    let prompt: LadderQuestion.Prompt
    let deadline: Date?

    private func words(_ s: String) -> String {
        if noButtons {
            return s.replacingOccurrences(of: "Press any button", with: "Tap below")
                .replacingOccurrences(of: "then press a color", with: "then tap an answer")
                .replacingOccurrences(of: "Press the color of your answer · host button for lifelines", with: "Tap your answer, or a lifeline")
        }
        return touch == nil ? s : s.replacingOccurrences(of: "ress any button", with: "ress any button, or tap below,")
    }

    var body: some View {
        HStack(spacing: 14) {
            switch prompt {
            case .none:
                EmptyView()
            case let .text(s):
                Text(words(s))
            case let .confirm(letter, family) where touch != nil:
                Text(family ? "Ask the family! Is it \(letter)?" : "Is \(letter) your final answer?")
            case let .confirm(letter, family):
                Text(family ? "Ask the family! Press" : "Final answer? Press")
                if let b = LadderQuestion.buttons[letter] {
                    Text(b.name).foregroundStyle(answerText(letter)).padding(.horizontal, 20).padding(.vertical, 3)
                        .background(Color(hex: b.color), in: RoundedRectangle(cornerRadius: 11))
                }
                Text(family ? "again to lock it in" : "again to lock it in, or change your mind")
            }
            if let deadline, prompt != .none {
                TimelineView(.periodic(from: .now, by: 0.25)) { tl in
                    Text("\(max(0, Int(deadline.timeIntervalSince(tl.date).rounded(.up))))")
                        .font(.display(58)).monospacedDigit().foregroundStyle(t.cream).frame(minWidth: 90)
                }
            }
        }
        .font(.display(35)).foregroundStyle(t.gold).lineLimit(1).minimumScaleFactor(0.6)
    }
}

private struct MoneyLadder: View {
    @Environment(\.colors) private var t
    let rungs: [LadderQuestion.Rung]

    var body: some View {
        VStack(spacing: 0) {
            ForEach(rungs.reversed()) { r in
                HStack(spacing: 8) {
                    Text("\(r.id)")
                    Spacer()
                    Text(Money.format(r.prize))
                    if r.safe { Text("SAFE").font(.display(17)) }
                }
                .font(.display(28)).lineLimit(1).minimumScaleFactor(0.7)
                .foregroundStyle(color(r.look))
                .padding(.horizontal, 16)
                .frame(maxHeight: 44)
                .background(r.look == .now ? t.gold : .clear, in: RoundedRectangle(cornerRadius: 11))
                .frame(maxHeight: .infinity)
            }
        }
        .padding(.vertical, 12).padding(.horizontal, 16)
        .background((t.palette.id == "classic" ? Color(hex: "#1a0b2e") : t.plum).opacity(0.88), in: RoundedRectangle(cornerRadius: 22))
        .overlay(RoundedRectangle(cornerRadius: 22).strokeBorder(Color.ink, lineWidth: 4))
    }

    private func color(_ look: LadderQuestion.Rung.Look) -> Color {
        switch look {
        case .won: t.zap
        case .now: .ink
        case .safe: t.cream
        case .plain: t.muted
        }
    }
}

/// The host button's menu: three lifelines and walking away, on the four player colors.
private struct LifelineMenu: View {
    @Environment(\.colors) private var t
    let q: LadderQuestion

    var body: some View {
        VStack(spacing: 32) {
            Text("Need a hand?").font(.display(76)).foregroundStyle(t.gold).inkShadow(5)
            AnswerGrid {
                ForEach(q.lifelines) { item($0.id, $0.name, $0.about, usable: $0.usable) }
                item("D", q.walkArmed ? "Really walk away?" : "Walk away",
                     q.walkArmed ? "Press yellow again to go home" : "Go home with \(Money.format(q.banked))", usable: true)
            }
            .frame(maxWidth: 1400)
            Text("Press the host button to go back").font(.display(35)).foregroundStyle(t.soft)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(t.night.opacity(0.93).padding(-400))   // past the edges of the screen
    }

    private func item(_ letter: String, _ name: String, _ about: String, usable: Bool) -> some View {
        LetterCard(letter: letter, color: Color(hex: LadderQuestion.buttons[letter]?.color ?? ""), height: 184) {
            VStack(alignment: .leading, spacing: 6) {
                Text(name).font(.display(45))
                Text(about).font(.body(27, bold: true))
            }
            .foregroundStyle(answerText(letter)).lineLimit(1).minimumScaleFactor(0.7)
        }
        .opacity(usable ? 1 : 0.28)
        .tappable(!usable ? nil : letter == "D" ? .walkAway : .lifeline(letter), id: "menu-\(letter)", label: name)
    }
}

/// The end of a climb: the winnings, how it went, and the all-time table by best climb.
struct LadderDoneView: View {
    @Environment(\.colors) private var t
    @Environment(\.noButtons) private var noButtons
    let result: LadderResult
    let leaderboard: [LeaderRow]

    var body: some View {
        VStack(spacing: 0) {
            ThemeImage(kind: .mascot).frame(height: leaderboard.isEmpty ? 280 : 200)
                .shadow(color: .black.opacity(0.4), radius: 0, y: 11)
            Text("\(result.seat?.name ?? "You") \(result.seat == nil ? "go" : "goes") home with".uppercased())
                .font(.display(34)).tracking(3.8).foregroundStyle(t.zap).padding(.top, 12)
            Text(Money.format(result.takeHome)).font(.display(150)).foregroundStyle(t.gold).inkOutline(5, drop: 8)
                .lineLimit(1).minimumScaleFactor(0.5)
            Text(result.summary).font(.display(32)).foregroundStyle(t.soft)
            if !leaderboard.isEmpty { table.padding(.top, 24) }
            Text(noButtons ? "Next up? Tap Play it again" : "Next up? Press your color to take the hot seat")
                .font(.display(34)).foregroundStyle(t.cream).padding(.top, 28)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private var table: some View {
        Grid(alignment: .leading, horizontalSpacing: 54, verticalSpacing: 6) {
            GridRow {
                ForEach(["ALL-TIME", "BEST", "CLIMBS"], id: \.self) {
                    Text($0).font(.display(22)).tracking(2.2).foregroundStyle(t.zap)
                }
            }
            ForEach(leaderboard.prefix(4).indices, id: \.self) { i in
                let r = leaderboard[i]
                GridRow {
                    HStack(spacing: 12) {
                        if r.avatar != nil { Avatar(path: r.avatar, color: "#514083", size: 37, border: 0) }
                        Text(r.name)
                    }
                    Text(Money.format(r.best))
                    Text("\(r.games)")
                }
                .font(.body(27))
                .foregroundStyle(r.name.lowercased() == result.seat?.name.lowercased() ? t.gold : t.cream)
            }
        }
    }
}

#if DEBUG
private struct LadderPreview: View {
    let name: String
    var body: some View {
        ZStack {
            StageBackground()
            if let s = Fixtures.load(name) { TVView(frame: TVFrame.from(s)) }
        }
    }
}

#Preview("Ladder title (16)") { LadderPreview(name: "ladder-title-seated") }
#Preview("Ladder, answers appearing (17)") { LadderPreview(name: "ladder-question") }
#Preview("Ladder question (18)") { LadderPreview(name: "ladder-choosing") }
#Preview("Ladder, chosen (19)") { LadderPreview(name: "ladder-selected") }
#Preview("Ladder menu (20)") { LadderPreview(name: "ladder-menu") }
#Preview("Ladder, 50:50 (21)") { LadderPreview(name: "ladder-fifty") }
#Preview("Ladder, right (24)") { LadderPreview(name: "ladder-right") }
#Preview("Ladder, wrong (25)") { LadderPreview(name: "ladder-wrong") }
#Preview("Ladder, the end (26)") { LadderPreview(name: "ladder-done") }
#endif
