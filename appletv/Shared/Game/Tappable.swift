import BuzzardKit
import SwiftUI

extension EnvironmentValues {
    /// Set where the game's screens can be touched (an iPad or iPhone). On a TV it's nil, and
    /// nothing on them is a button.
    @Entry var touch: (@MainActor (ScreenTap) -> Void)?
    /// There's no hub, so no colored buttons to press: everything is tapped.
    @Entry var noButtons = false
}

extension View {
    /// A button where there's touch and `tap` means something now; otherwise just the view.
    func tappable(_ tap: ScreenTap?, id: String, label: String) -> some View {
        modifier(Tappable(tap: tap, id: id, label: label))
    }
}

private struct Tappable: ViewModifier {
    let tap: ScreenTap?
    let id: String
    let label: String
    @Environment(\.touch) private var touch

    func body(content: Content) -> some View {
        if let touch {
            // Always a button here, so the view keeps its identity (and animations) as it turns on and off.
            Button { if let tap { touch(tap) } } label: { content.contentShape(Rectangle()) }
                .buttonStyle(Pressed())
                .allowsHitTesting(tap != nil)
                .accessibilityLabel(label)
                .accessibilityIdentifier(id)
        } else {
            content
        }
    }
}

private struct Pressed: ButtonStyle {
    func makeBody(configuration c: Configuration) -> some View {
        c.label.brightness(c.isPressed ? 0.12 : 0).scaleEffect(c.isPressed ? 0.97 : 1)
    }
}
