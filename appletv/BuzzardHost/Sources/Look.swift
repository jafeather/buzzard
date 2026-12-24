import BuzzardKit
import SwiftUI

// The host's look: the web host page's (static/host.css), with iOS controls. Colors come from the
// hub's theme through `@Environment(\.colors)`, and text follows the Dynamic Type size.

extension Font {
    /// Lilita One, for headings and buttons.
    static func lilita(_ size: CGFloat) -> Font { .custom("LilitaOne", size: size, relativeTo: .body) }
    /// Nunito, for everything else.
    static func nunito(_ size: CGFloat, bold: Bool = false) -> Font {
        .custom(bold ? "NunitoExtraLight-Black" : "NunitoExtraLight-Bold", size: size, relativeTo: .body)
    }
}

/// The cartoon buttons: a colored face with a thick outline and a hard shadow.
struct ChunkyButton: ButtonStyle {
    enum Kind { case plain, go, gold, right, wrong, quiet }
    var kind = Kind.plain
    var small = false
    var fill = true
    @Environment(\.colors) private var t
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration c: Configuration) -> some View {
        let shape = RoundedRectangle(cornerRadius: small ? 10 : 13)
        c.label
            .font(.lilita(small ? 15 : 18))
            .multilineTextAlignment(.center)
            .foregroundStyle(enabled ? text : t.cream.opacity(0.6))
            .padding(.horizontal, small ? 12 : 14)
            .frame(maxWidth: fill ? .infinity : nil, minHeight: small ? 40 : 50)
            .background(face.opacity(enabled ? 1 : 0.3), in: shape)
            .overlay(shape.strokeBorder(kind == .quiet ? t.coral.opacity(enabled ? 1 : 0.4) : .ink, lineWidth: 2))
            .background(shape.fill(Color.ink).offset(y: c.isPressed || kind == .quiet ? 0 : 3))
            .offset(y: c.isPressed ? 2 : 0)
            .contentShape(shape)
    }

    private var face: Color {
        switch kind {
        case .plain: t.wing
        case .go: t.zap
        case .gold: t.gold
        case .right: Color(hex: "#2f9e57")
        case .wrong: t.coral
        case .quiet: t.night
        }
    }

    private var text: Color {
        switch kind {
        case .plain, .right: t.cream
        case .go, .gold, .wrong: .ink
        case .quiet: t.coral
        }
    }
}

extension ButtonStyle where Self == ChunkyButton {
    static func chunky(_ kind: ChunkyButton.Kind = .plain, small: Bool = false, fill: Bool = true) -> ChunkyButton {
        ChunkyButton(kind: kind, small: small, fill: fill)
    }
}

/// A button (or link) that is only text, in a form or list. Gold, because the forms' own text color
/// would otherwise make it look like a label; coral for something that removes.
struct TextButton: ButtonStyle {
    var color: Color?
    var row = false                     // alone in its row, so all of the row can be tapped
    @Environment(\.colors) private var t
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration c: Configuration) -> some View {
        c.label
            .foregroundStyle(color ?? (c.role == .destructive ? t.coral : t.gold))
            .frame(maxWidth: row ? .infinity : nil, minHeight: 28, alignment: .leading)
            .opacity(!enabled ? 0.45 : c.isPressed ? 0.6 : 1)
            .contentShape(Rectangle())
    }
}

extension ButtonStyle where Self == TextButton {
    static func text(_ color: Color? = nil) -> TextButton { TextButton(color: color) }
    static var textRow: TextButton { TextButton(row: true) }
}

/// A titled panel on the Play screen.
struct Panel<Content: View>: View {
    var title: String?
    @ViewBuilder let content: Content
    @Environment(\.colors) private var t

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let title {
                Text(title).font(.lilita(15)).textCase(.uppercase).kerning(1).foregroundStyle(t.zap)
                    .accessibilityAddTraits(.isHeader)
            }
            VStack(alignment: .leading, spacing: 10) { content }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(12)
                .background(t.plum, in: RoundedRectangle(cornerRadius: 14))
                .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(Color.ink, lineWidth: 2))
        }
    }
}

struct Note: View {
    let text: String
    var bad = false
    @Environment(\.colors) private var t
    init(_ text: String, bad: Bool = false) { self.text = text; self.bad = bad }

    var body: some View {
        Text(text).font(.nunito(13, bold: bad)).foregroundStyle(bad ? t.coral : t.muted)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// A small label, like "on the TV" on a game.
struct Tag: View {
    let text: String
    @Environment(\.colors) private var t

    var body: some View {
        Text(text).font(.nunito(11, bold: true)).foregroundStyle(t.soft)
            .padding(.horizontal, 7).padding(.vertical, 2).background(t.wing.opacity(0.7), in: Capsule())
    }
}

struct Dot: View {
    let color: String
    var body: some View {
        Circle().fill(Color(hex: color)).overlay(Circle().strokeBorder(Color.ink, lineWidth: 2)).frame(width: 18, height: 18)
    }
}

extension View {
    /// A Form or List in the theme's colors.
    func themedForm(_ t: ThemeColors) -> some View {
        scrollContentBackground(.hidden).background(t.night.ignoresSafeArea()).foregroundStyle(t.cream)
    }

    /// The navigation and tab bars in the theme's colors.
    func themedBars(_ t: ThemeColors) -> some View {
        toolbarBackground(t.night, for: .navigationBar, .tabBar).toolbarBackground(.visible, for: .navigationBar, .tabBar)
    }

    /// Asks before doing `ask`.
    func confirms(_ ask: Binding<Ask?>) -> some View {
        alert(ask.wrappedValue?.title ?? "", isPresented: Binding(get: { ask.wrappedValue != nil }, set: { if !$0 { ask.wrappedValue = nil } }),
              presenting: ask.wrappedValue) { a in
            Button(a.button, role: a.destructive ? .destructive : nil, action: a.action)
            Button("Cancel", role: .cancel) {}
        } message: { a in
            Text(a.message)
        }
    }
}

/// A question before something that can't be taken back with one tap.
struct Ask {
    var title: String
    var message = ""
    var button: String
    var destructive = false
    var action: () -> Void
}

/// A control for a value that lives on the hub. It shows the new value at once, and goes back to
/// the hub's if the hub refuses it.
struct HubValue<V: Equatable, Content: View>: View {
    let value: V
    let send: (V) async -> Bool
    @ViewBuilder let content: (Binding<V>) -> Content
    @State private var pending: V?

    var body: some View {
        content(Binding(get: { pending ?? value }, set: { new in
            guard new != pending ?? value else { return }
            pending = new
            Task { if !(await send(new)) { pending = nil } }
        }))
        .onChange(of: value) { pending = nil }
    }
}

/// A switch for a hub setting, with a line of explanation.
struct HubToggle: View {
    let title: String
    var note: String?
    let value: Bool
    let send: (Bool) async -> Bool

    var body: some View {
        HubValue(value: value, send: send) { on in
            Toggle(isOn: on) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(title)
                    if let note { Note(note) }
                }
            }
        }
    }
}

/// A slider for a hub setting: sent when let go, not on the way.
struct HubSlider: View {
    let title: String
    let value: Int
    let range: ClosedRange<Double>
    let step: Double
    let label: (Int) -> String
    let send: (Int) async -> Bool
    @State private var draft: Double?

    var body: some View {
        let shown = Int((draft ?? Double(value)).rounded())
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(title)
                Spacer()
                Text(label(shown)).font(.nunito(16, bold: true)).monospacedDigit()
            }
            Slider(value: Binding(get: { min(max(draft ?? Double(value), range.lowerBound), range.upperBound) }, set: { draft = $0 }),
                   in: range, step: step) { Text(title) } onEditingChanged: { editing in
                guard !editing, let d = draft else { return }
                let new = Int(d.rounded())
                if new == value { draft = nil; return }
                Task { if !(await send(new)) { draft = nil } }
            }
            .accessibilityValue(label(shown))
        }
        .onChange(of: value) { draft = nil }
    }
}
