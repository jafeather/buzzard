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

    /// The seasonal themes (the hub's static/season.css and season.js): the line just inside a
    /// tile's outline, and a fainter one inside it (with its opacity); what decorates the top of the
    /// categories; candy-striped tile corners; how each of the theme's little pictures moves over
    /// the screen; and colors for fireworks.
    public var frame: (String, String, Double)?
    public var trim: Trim?
    public var candyCorners = false
    public var sky: [SeasonSky.Move] = []
    public var fireColors: [String] = []

    public enum Trim: Equatable, Sendable {
        /// Folded ribbon over the two top corners.
        case corners(String)
        /// A stripe along the top in blocks of these colors, this high.
        case stripe([String], Double)
        /// A cobweb in the top left corner.
        case web
        /// A line of sprinkles.
        case sprinkles([String])
        /// Half circles hanging from the top edge, this wide.
        case scallops(String, Double)
        /// The theme's first picture in both top corners, with or without a plaid stripe.
        case pictures(plaid: Bool)
    }

    public static func == (a: Palette, b: Palette) -> Bool { a.id == b.id && a.banner == b.banner }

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

    /// The seasonal themes, from the hub's themes/<id>/theme.css.
    public static let seasons: [Palette] = [
        Palette(
            id: "valentines", night: "#100711", plum: "#260f22", plum2: "#391329", wing: "#8e3558", coral: "#ff7083",
            gold: "#ffd66b", cream: "#fff4df", zap: "#f8a8c7", ink: "#180815", soft: "#f8dce9", muted: "#c29aae",
            usedCell: "#150810", cell: ("#4c1835", "#250b20"), altCell: nil,
            category: ("#ffd0d9", "#f69cb5"), categoryText: "#2b1020",
            overlay: ("#3d142d", "#100711"), vignette: "#100711",
            timerStripes: ("#f8a8c7", "#ffd66b"), cardStripes: ("#f8a8c7", "#8e3558"),
            banner: "♥ Valentine's Edition ♥",
            frame: ("#c4527c", "#ffd66b", 0.33), trim: .corners("#c2255c"), sky: [.rise, .fall]),
        Palette(
            id: "stpatricks", night: "#06110d", plum: "#0c241b", plum2: "#153f2c", wing: "#327255", coral: "#ff8190",
            gold: "#ffd86b", cream: "#fff6e7", zap: "#77e9b5", ink: "#140a18", soft: "#f4e7fa", muted: "#bcafcb",
            usedCell: "#06110d", cell: ("#153f2c", "#0c241b"), altCell: nil,
            category: ("#ffe18b", "#ddbb57"), categoryText: "#1d1021",
            overlay: ("#153f2c", "#06110d"), vignette: "#06110d",
            timerStripes: ("#ffd86b", "#77e9b5"), cardStripes: ("#ffd86b", "#327255"),
            banner: "☘ St. Patrick's Edition ☘",
            frame: ("#c9a03a", "#ffd86b", 0.40), trim: .pictures(plaid: false), sky: [.fall, .fall]),
        Palette(
            id: "july4", night: "#070b1b", plum: "#111d38", plum2: "#1d335b", wing: "#41628c", coral: "#ff8190",
            gold: "#ffe07a", cream: "#fff6e7", zap: "#95cfff", ink: "#140a18", soft: "#f4e7fa", muted: "#bcafcb",
            usedCell: "#070b1b", cell: ("#1d335b", "#111d38"), altCell: nil,
            category: ("#fff2ca", "#f5c66a"), categoryText: "#1d1021",
            overlay: ("#1d335b", "#070b1b"), vignette: "#070b1b",
            timerStripes: ("#ffe07a", "#95cfff"), cardStripes: ("#ffe07a", "#41628c"),
            banner: "★ Fourth of July Edition ★",
            frame: ("#c8273d", "#fff6e7", 0.40), trim: .stripe(["#c8273d", "#ffffff"], 15), sky: [.fall, .fall], fireColors: ["#ff4d5e", "#ffffff", "#5aa2ff", "#ffe07a"]),
        Palette(
            id: "halloween", night: "#0d0717", plum: "#21112e", plum2: "#3b1b4b", wing: "#605c58", coral: "#ff8190",
            gold: "#ffd06a", cream: "#fff6e7", zap: "#b7f478", ink: "#140a18", soft: "#f4e7fa", muted: "#bcafcb",
            usedCell: "#0d0717", cell: ("#3b1b4b", "#21112e"), altCell: nil,
            category: ("#ffd994", "#f5ad61"), categoryText: "#1d1021",
            overlay: ("#3b1b4b", "#0d0717"), vignette: "#0d0717",
            timerStripes: ("#ffd06a", "#b7f478"), cardStripes: ("#ffd06a", "#605c58"),
            banner: "Halloween Edition",
            frame: ("#d9691e", "#ffd06a", 0.25), trim: .web, sky: [.fly, .rise]),
        Palette(
            id: "thanksgiving", night: "#130a0c", plum: "#2d1720", plum2: "#482333", wing: "#7f534d", coral: "#ff8190",
            gold: "#ffe09a", cream: "#fff6e7", zap: "#ffc48a", ink: "#140a18", soft: "#f4e7fa", muted: "#bcafcb",
            usedCell: "#130a0c", cell: ("#482333", "#2d1720"), altCell: nil,
            category: ("#ffe3b0", "#e9b86d"), categoryText: "#1d1021",
            overlay: ("#482333", "#130a0c"), vignette: "#130a0c",
            timerStripes: ("#ffe09a", "#ffc48a"), cardStripes: ("#ffe09a", "#7f534d"),
            banner: "Thanksgiving Edition",
            frame: ("#c98a3c", "#ffe09a", 0.25), trim: .pictures(plaid: true), sky: [.fall, .fall]),
        Palette(
            id: "birthday", night: "#10091b", plum: "#251336", plum2: "#402153", wing: "#535e7e", coral: "#ff8190",
            gold: "#ffe279", cream: "#fff6e7", zap: "#80eee2", ink: "#140a18", soft: "#f4e7fa", muted: "#bcafcb",
            usedCell: "#10091b", cell: ("#402153", "#251336"), altCell: nil,
            category: ("#fff0b3", "#f8cf70"), categoryText: "#1d1021",
            overlay: ("#402153", "#10091b"), vignette: "#10091b",
            timerStripes: ("#ffe279", "#80eee2"), cardStripes: ("#ffe279", "#535e7e"),
            banner: "Happy Birthday!",
            frame: ("#ff5c9a", "#80eee2", 0.40), trim: .sprinkles(["#ff2188", "#00a89e", "#5f3cff"]), candyCorners: true, sky: [.rise, .fall]),
        Palette(
            id: "winter", night: "#06101a", plum: "#102638", plum2: "#193d53", wing: "#3c7187", coral: "#ff8190",
            gold: "#d7f5ff", cream: "#fff6e7", zap: "#8eeaff", ink: "#140a18", soft: "#f4e7fa", muted: "#bcafcb",
            usedCell: "#06101a", cell: ("#193d53", "#102638"), altCell: nil,
            category: ("#eafbff", "#a9dceb"), categoryText: "#1d1021",
            overlay: ("#193d53", "#06101a"), vignette: "#06101a",
            timerStripes: ("#d7f5ff", "#8eeaff"), cardStripes: ("#d7f5ff", "#3c7187"),
            banner: "❄ Winter Edition ❄",
            frame: ("#7cc4de", "#d7f5ff", 0.33), trim: .stripe(["#ffffff"], 11), sky: [.fall, .fall]),
        Palette(
            id: "easter", night: "#100d1a", plum: "#242036", plum2: "#38304f", wing: "#586974", coral: "#ff8190",
            gold: "#fff0a0", cream: "#fff6e7", zap: "#a2edcc", ink: "#140a18", soft: "#f4e7fa", muted: "#bcafcb",
            usedCell: "#100d1a", cell: ("#38304f", "#242036"), altCell: nil,
            category: ("#fff3ba", "#e6c878"), categoryText: "#1d1021",
            overlay: ("#38304f", "#100d1a"), vignette: "#100d1a",
            timerStripes: ("#fff0a0", "#a2edcc"), cardStripes: ("#fff0a0", "#586974"),
            banner: "Spring Edition",
            frame: ("#7fd9b0", "#ffb3dc", 0.40), trim: .scallops("#f08cc0", 26), sky: [.fall, .fly]),
        Palette(
            id: "summer", night: "#061316", plum: "#0b2a30", plum2: "#15434a", wing: "#327677", coral: "#ff8190",
            gold: "#ffe18a", cream: "#fff6e7", zap: "#76ede0", ink: "#140a18", soft: "#f4e7fa", muted: "#bcafcb",
            usedCell: "#061316", cell: ("#15434a", "#0b2a30"), altCell: nil,
            category: ("#ffe9aa", "#edc475"), categoryText: "#1d1021",
            overlay: ("#15434a", "#061316"), vignette: "#061316",
            timerStripes: ("#ffe18a", "#76ede0"), cardStripes: ("#ffe18a", "#327677"),
            banner: "☀ Summer Edition ☀",
            frame: ("#f2774f", "#ffe18a", 0.33), trim: .scallops("#17877f", 48), sky: [.fall, .rise]),
    ]

    /// `banner`: the hub's line under the logo, when it sends one (a birthday's has the names).
    public static func forTheme(_ id: String?, banner: String? = nil) -> Palette {
        var p: Palette = switch id {
        case "christmas": .christmas
        case "newyear": .newyear
        default: seasons.first { $0.id == id } ?? .classic
        }
        if let banner, p.id != "classic" { p.banner = banner }
        return p
    }

    /// Gifts alternate like the web's `.val:nth-child(even)`: by column when the board has an
    /// even number of columns, a checkerboard when it's odd (categories count as children too).
    public static func altCell(column: Int, row: Int, columns: Int) -> Bool {
        (columns + row * columns + column + 1) % 2 == 0
    }
}
