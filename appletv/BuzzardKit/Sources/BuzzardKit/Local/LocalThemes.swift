import Foundation

/// The hub's themes without a hub: its theme folders (software/buzzard/static/themes) are in the app,
/// and this picks one by date the way themes.py does. Birthdays stay on the hub.
public struct LocalThemes {
    struct File: Decodable {
        struct Window: Decodable { var from: String?; var to: String?; var rule: String?; var before: Int?; var after: Int? }
        var id: String
        var label: String?
        var dates: [Window]?
        var priority: Int?
        var banner: String?
        var bits: [String]?
        var assets: [String: String]?
    }

    let folder: URL?
    let files: [File]

    public init(folder: URL?) {
        self.folder = folder
        let names = folder.flatMap { try? FileManager.default.contentsOfDirectory(atPath: $0.path) } ?? []
        files = names.sorted().compactMap { name in
            guard let d = try? Data(contentsOf: folder!.appendingPathComponent("\(name)/theme.json")) else { return nil }
            return try? JSONDecoder().decode(File.self, from: d)
        }
    }

    /// Every theme to choose from: (id, name).
    public var choices: [(id: String, label: String)] { files.filter { $0.id != "birthday" }.map { ($0.id, $0.label ?? $0.id) } }

    /// The id for a day; `choice` is "auto" (by date) or an id.
    public func id(_ choice: String, on day: Date = Date(), calendar: Calendar = .current) -> String {
        if choice != "auto", files.contains(where: { $0.id == choice }) { return choice }
        let c = calendar.dateComponents([.year, .month, .day], from: day), year = c.year ?? 2000
        let today = Self.md(c.month ?? 1, c.day ?? 1)
        let hits = files.filter { f in (f.dates ?? []).contains { w in
            guard let (from, to) = Self.window(w, year) else { return false }
            return from <= to ? from <= today && today <= to : today >= from || today <= to
        } }
        let top = hits.map { $0.priority ?? 0 }.max()
        return hits.first { ($0.priority ?? 0) == top }?.id ?? "classic"
    }

    /// `theme` as the hub sends it, with its pictures as files in the app.
    func state(_ choice: String) -> [String: Any] {
        let id = id(choice)
        guard let f = files.first(where: { $0.id == id }), let folder else { return ["id": id] }
        func file(_ name: String) -> String { folder.appendingPathComponent("\(id)/\(name)").absoluteString }
        var out: [String: Any] = ["id": id, "label": f.label ?? id, "bits": (f.bits ?? []).map(file), "assets": (f.assets ?? [:]).mapValues(file)]
        if let b = f.banner { out["banner"] = b }
        return out
    }

    private static func md(_ m: Int, _ d: Int) -> String { String(format: "%02d-%02d", m, d) }

    private static func window(_ w: File.Window, _ year: Int) -> (String, String)? {
        if let from = w.from, let to = w.to { return (from, to) }
        var utc = Calendar(identifier: .gregorian)
        utc.timeZone = TimeZone(identifier: "UTC")!
        let day: DateComponents
        switch w.rule {
        case "easter": day = easter(year)
        case "thanksgiving":                                // the 4th Thursday of November
            let first = utc.component(.weekday, from: utc.date(from: DateComponents(year: year, month: 11, day: 1))!)
            day = DateComponents(year: year, month: 11, day: 1 + (5 - first + 7) % 7 + 21)
        default: return nil
        }
        let date = utc.date(from: day)!
        func shifted(_ days: Int) -> String {
            let c = utc.dateComponents([.month, .day], from: utc.date(byAdding: .day, value: days, to: date)!)
            return md(c.month!, c.day!)
        }
        return (shifted(-(w.before ?? 0)), shifted(w.after ?? 0))
    }

    /// Western Easter Sunday, as in themes.py.
    static func easter(_ year: Int) -> DateComponents {
        let a = year % 19, b = year / 100, c = year % 100
        let h = (19 * a + b - b / 4 - (b - (b + 8) / 25 + 1) / 3 + 15) % 30
        let k = (32 + 2 * (b % 4) + 2 * (c / 4) - h - c % 4) % 7
        let m = (a + 11 * h + 22 * k) / 451
        let n = h + k - 7 * m + 114
        return DateComponents(year: year, month: n / 31, day: n % 31 + 1)
    }
}
