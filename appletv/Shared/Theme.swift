import BuzzardKit
import Observation
import SwiftUI

/// The theme's colors (BuzzardKit's Palette) as SwiftUI colors. Views read them with
/// `@Environment(\.colors) private var t`. The outline ink stays `Color.ink` in every theme.
struct ThemeColors {
    let palette: Palette
    init(_ p: Palette) { palette = p }

    var night: Color { Color(hex: palette.night) }
    var plum: Color { Color(hex: palette.plum) }
    var plum2: Color { Color(hex: palette.plum2) }
    var wing: Color { Color(hex: palette.wing) }
    var coral: Color { Color(hex: palette.coral) }
    var gold: Color { Color(hex: palette.gold) }
    var cream: Color { Color(hex: palette.cream) }
    var zap: Color { Color(hex: palette.zap) }
    var soft: Color { Color(hex: palette.soft) }
    var muted: Color { Color(hex: palette.muted) }
    var usedCell: Color { Color(hex: palette.usedCell) }
    var cellTop: Color { Color(hex: palette.cell.0) }
    var cellBottom: Color { Color(hex: palette.cell.1) }
}

extension EnvironmentValues {
    @Entry var colors = ThemeColors(.classic)
    @Entry var art: ThemeArt?
}

/// The hub's theme pictures (logo, mascot, stage), loaded when `theme.id` or `boot` changes and
/// kept by URLCache. The bundled classic art shows while they load, or if they can't.
@MainActor @Observable
final class ThemeArt {
    private(set) var logo: UIImage?
    private(set) var mascot: UIImage?
    private(set) var stage: UIImage?
    /// The seasonal themes' little pictures, for SeasonView. All of them, or none.
    private(set) var bits: [UIImage] = []
    @ObservationIgnored private var key: String?
    @ObservationIgnored private var bootSeen: String?

    func update(theme: Theme?, boot: String?, base: URL) {
        let key = "\(theme?.id ?? "")|\(boot ?? "")"
        guard key != self.key, let assets = theme?.assets else { return }
        // A new boot means the hub restarted, maybe updated: skip the cache once.
        let fresh = bootSeen != nil && boot != bootSeen
        self.key = key
        bootSeen = boot
        Task {
            async let l = Self.fetch(assets.logo, base, fresh)
            async let m = Self.fetch(assets.mascot, base, fresh)
            async let s = Self.fetch(assets.stage, base, fresh)
            var bits: [UIImage] = []
            for path in theme?.bits ?? [] {
                if let image = await Self.fetch(path, base, fresh) { bits.append(image) }
            }
            let (logo, mascot, stage) = await (l, m, s)
            guard self.key == key else { return }       // the theme changed again meanwhile
            self.logo = logo; self.mascot = mascot; self.stage = stage
            self.bits = bits.count == theme?.bits?.count ? bits : []
        }
    }

    private static func fetch(_ path: String?, _ base: URL, _ fresh: Bool) async -> UIImage? {
        guard let path, let url = URL(string: path, relativeTo: base)?.absoluteURL else { return nil }
        if url.isFileURL { return UIImage(contentsOfFile: url.path) }      // playing without a hub
        var req = URLRequest(url: url, timeoutInterval: 15)
        if fresh { req.cachePolicy = .reloadRevalidatingCacheData }
        guard let (data, resp) = try? await URLSession.shared.data(for: req),
              (resp as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return UIImage(data: data)                          // WebP and JPEG decode natively
    }
}

/// The theme's logo or mascot from the hub, or the bundled one.
struct ThemeImage: View {
    enum Kind { case logo, mascot }
    let kind: Kind
    @Environment(\.art) private var art

    var body: some View {
        let hub = kind == .logo ? art?.logo : art?.mascot
        if let hub {
            Image(uiImage: hub).resizable().scaledToFit()
        } else {
            Image(kind == .logo ? "Logo" : "Mascot").resizable().scaledToFit()
        }
    }
}
