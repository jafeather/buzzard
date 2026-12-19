import SwiftUI

// The classic look (software/buzzard/static/theme.css). Colors live in Art/Assets.xcassets;
// `ink` isn't there because it's only ever an outline.
extension Color {
    static let night = Color("Night"), plum = Color("Plum"), plum2 = Color("Plum2"), wing = Color("Wing")
    static let coral = Color("Coral"), gold = Color("Gold"), cream = Color("Cream"), zap = Color("Zap")
    static let ink = Color(hex: "#2b142a")
    static let usedCell = Color(hex: "#1a0a2e")

    /// "#rrggbb" (a player's color from the hub). Anything else is grey.
    init(hex: String) {
        let s = hex.hasPrefix("#") ? String(hex.dropFirst()) : hex
        let v = s.count == 6 ? UInt32(s, radix: 16) ?? 0x888888 : 0x888888
        self.init(red: Double(v >> 16 & 0xff) / 255, green: Double(v >> 8 & 0xff) / 255, blue: Double(v & 0xff) / 255)
    }
}

extension Font {
    /// Lilita One, the web TV's display font.
    static func display(_ size: CGFloat) -> Font { .custom("LilitaOne", fixedSize: size) }
    /// Nunito. The TTFs (converted from the hub's WOFF2) carry these PostScript names.
    static func body(_ size: CGFloat, bold: Bool = false) -> Font {
        .custom(bold ? "NunitoExtraLight-Black" : "NunitoExtraLight-Bold", fixedSize: size)
    }
}

/// The stage photo with the web TV's dark vignette over it, behind every screen.
struct StageBackground: View {
    var body: some View {
        ZStack {
            Color.night
            Image("Stage").resizable().scaledToFill()
            RadialGradient(colors: [Color.night.opacity(0.8), Color.night.opacity(0.4), .clear],
                           center: UnitPoint(x: 0.5, y: 0.45), startRadius: 0, endRadius: 1100)
        }
        .ignoresSafeArea()
    }
}

/// Text with the cartoon drop shadow the web uses (`text-shadow: .35vh .35vh 0 var(--ink)`).
extension View {
    func inkShadow(_ r: CGFloat = 4) -> some View { shadow(color: .ink, radius: 0, x: r, y: r) }
}
