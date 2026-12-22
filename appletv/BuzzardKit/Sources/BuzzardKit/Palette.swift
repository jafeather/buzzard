import Foundation

/// Colors per theme id, from each theme's CSS (static/theme.css, themes/<id>/theme.css),
/// plus which decorations the theme draws. An unknown id gets classic, so a new hub theme
/// still looks right, just without its own colors.
public struct Palette: Equatable, Sendable {
    public var id: String
    public var night, plum, plum2, wing, coral, gold, cream, zap, ink, soft, muted: String
    /// A board cell with its clue used.
    public var usedCell: String
    /// Value cells, top to bottom. `altCell` is the second color when cells alternate (gifts).
    public var cell: (String, String)
    public var altCell: (String, String)?
    public var category: (String, String)
    /// A color partway down the category cells (at 55%), and the category lettering (nil: cream).
    public var categoryMiddle: String?
    public var categoryText: String?
    /// The glow behind clue screens, center to edge.
    public var overlay: (String, String)
    /// The darkening over the stage photo (center color).
    public var vignette: String
    /// Christmas: gift ribbons and bows, snow on the categories, falling snow, string lights.
    public var gifts = false, snowCaps = false, snow = false, lights = false
    /// New Year's: a gold foil frame on the tiles, confetti flecks on the categories, and falling
    /// confetti with fireworks.
    public var goldFrame = false, flecks = false, fireworks = false
    /// Two-color diagonal stripes for the buzz timer, and for a streamer under each score card.
    public var timerStripes: (String, String)?
    public var cardStripes: (String, String)?
    /// A line under the title screen's logo, and its color (nil: zap).
    public var banner: String?
    public var bannerColor: String?

    public static func == (a: Palette, b: Palette) -> Bool { a.id == b.id }

    public static let classic = Palette(
        id: "classic", night: "#07001f", plum: "#23033a", plum2: "#351056", wing: "#514083", coral: "#ff8067",
        gold: "#ffbf3f", cream: "#fcecc0", zap: "#27c1a9", ink: "#2b142a", soft: "#e5dcf7", muted: "#b7a8d9",
        usedCell: "#1a0a2e", cell: ("#514083", "#3b2c6b"), altCell: nil, category: ("#351056", "#351056"),
        overlay: ("#351056", "#07001f"), vignette: "#07001f")

    public static let christmas = Palette(
        id: "christmas", night: "#03101e", plum: "#0e2a22", plum2: "#14392d", wing: "#1e5c46", coral: "#ff5b62",
        gold: "#ffcf4d", cream: "#fff8ec", zap: "#7de8b0", ink: "#170a12", soft: "#e4f1ff", muted: "#a8c2d4",
        usedCell: "#071a2c", cell: ("#e0243a", "#7d0a1c"), altCell: ("#1f8a5c", "#0c4630"),
        category: ("#1d6a4f", "#0d3a2b"), overlay: ("#0f3a2c", "#020a18"), vignette: "#020a18",
        gifts: true, snowCaps: true, snow: true, lights: true,
        timerStripes: ("#ffffff", "#e8202f"), cardStripes: ("#ffffff", "#e8202f"),
        banner: "❄  Christmas Edition  ❄")

    public static let newyear = Palette(
        id: "newyear", night: "#0e0120", plum: "#1c0838", plum2: "#2a0f4e", wing: "#4a2a7a", coral: "#ff6f91",
        gold: "#ffd35a", cream: "#fff6e0", zap: "#3fc9b4", ink: "#120414", soft: "#efe4ff", muted: "#b9a6d6",
        usedCell: "#12021f", cell: ("#3a1866", "#1a0634"), altCell: nil,
        category: ("#ffe08a", "#b8862a"), categoryMiddle: "#e0a93a", categoryText: "#120414",
        overlay: ("#2e0f52", "#0e0120"), vignette: "#0e0120",
        goldFrame: true, flecks: true, fireworks: true,
        timerStripes: ("#ffd35a", "#f4e6c0"), cardStripes: ("#ffd35a", "#4a2a7a"),
        banner: "✦  New Year's Edition  ✦", bannerColor: "#ffd35a")

    public static func forTheme(_ id: String?) -> Palette {
        switch id {
        case "christmas": .christmas
        case "newyear": .newyear
        default: .classic
        }
    }

    /// Gifts alternate like the web's `.val:nth-child(even)`: by column when the board has an
    /// even number of columns, a checkerboard when it's odd (categories count as children too).
    public static func altCell(column: Int, row: Int, columns: Int) -> Bool {
        (columns + row * columns + column + 1) % 2 == 0
    }
}
