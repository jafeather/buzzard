import SwiftUI

// The classic look (software/buzzard/static/theme.css). Colors live in Art/Assets.xcassets;
// `ink` isn't there because it's only ever an outline.
extension Color {
    static let night = Color("Night"), plum = Color("Plum"), plum2 = Color("Plum2"), wing = Color("Wing")
    static let coral = Color("Coral"), gold = Color("Gold"), cream = Color("Cream"), zap = Color("Zap")
    static let ink = Color(hex: "#2b142a")
    static let soft = Color(hex: "#e5dcf7"), muted = Color(hex: "#b7a8d9")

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

/// The stage photo (the theme's, from the hub, or the bundled one) with the web TV's dark
/// vignette over it, behind every screen.
struct StageBackground: View {
    @Environment(\.colors) private var t
    @Environment(\.art) private var art

    var body: some View {
        let v = Color(hex: t.palette.vignette)
        ZStack {
            t.night
            if let stage = art?.stage {
                Image(uiImage: stage).resizable().scaledToFill()
            } else {
                Image("Stage").resizable().scaledToFill()
            }
            RadialGradient(colors: [v.opacity(0.8), v.opacity(0.4), .clear],
                           center: UnitPoint(x: 0.5, y: 0.45), startRadius: 0, endRadius: 1100)
        }
        .ignoresSafeArea()
    }
}

/// The dark glow behind clue, Daily Double, Final and game-over screens (the web's .overlay).
struct OverlayBackground: View {
    @Environment(\.colors) private var t

    var body: some View {
        RadialGradient(colors: [Color(hex: t.palette.overlay.0).opacity(0.95), Color(hex: t.palette.overlay.1).opacity(0.96)],
                       center: .center, startRadius: 0, endRadius: 1300)
            .ignoresSafeArea()
    }
}

/// Text with the cartoon drop shadow the web uses (`text-shadow: .35vh .35vh 0 var(--ink)`).
extension View {
    func inkShadow(_ r: CGFloat = 4) -> some View { shadow(color: .ink, radius: 0, x: r, y: r) }
}

extension View {
    /// A thick ink outline plus drop shadow, for the big DAILY DOUBLE lettering
    /// (`-webkit-text-stroke` on the web).
    func inkOutline(_ w: CGFloat, drop: CGFloat) -> some View {
        self.shadow(color: .ink, radius: 0, x: w, y: 0).shadow(color: .ink, radius: 0, x: -w, y: 0)
            .shadow(color: .ink, radius: 0, x: 0, y: w).shadow(color: .ink, radius: 0, x: 0, y: -w)
            .shadow(color: .ink, radius: 0, x: drop, y: drop)
    }
}

/// Dark text on yellow, white on the other player colors (tv.html's textOn()).
func textOn(_ hex: String) -> Color { hex.lowercased() == "#fdd835" ? .black : .white }
