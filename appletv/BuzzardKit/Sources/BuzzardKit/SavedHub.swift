import Foundation

/// The hub an app shows, remembered in UserDefaults so the picker only appears on first launch
/// (and when someone asks for another hub).
public struct SavedHub: Codable, Equatable, Sendable {
    public var name: String            // "Buzzard on buzzard", or the address typed in
    public var url: URL                // http(s)://<hub>
    /// The hub's Bonjour TXT `id`, when it was picked from the list: lets the app follow it to a
    /// new address. Nil for an address typed by hand.
    public var id: String?

    public init(name: String, url: URL, id: String? = nil) {
        self.name = name; self.url = url; self.id = id
    }

    private static let key = "hub"

    public static func load() -> SavedHub? {
        UserDefaults.standard.data(forKey: key).flatMap { try? JSONDecoder().decode(SavedHub.self, from: $0) }
    }

    public static func save(_ hub: SavedHub?) {
        if let hub, let data = try? JSONEncoder().encode(hub) {
            UserDefaults.standard.set(data, forKey: key)
        } else {
            UserDefaults.standard.removeObject(forKey: key)
        }
    }

    /// An address typed by hand: "buzzard.local", "192.168.1.20", "https://s1.example.com".
    /// Without a scheme, LAN names and IPs get http (the hub listens on port 80) and anything
    /// else gets https.
    public static func from(typed text: String) -> SavedHub? {
        var s = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !s.isEmpty else { return nil }
        if !s.contains("://") {
            let host = s.split(separator: "/").first.map(String.init)?.split(separator: ":").first.map(String.init) ?? s
            let local = host.hasSuffix(".local") || !host.contains(".")
                || host.allSatisfy { $0.isNumber || $0 == "." }
            s = (local ? "http://" : "https://") + s
        }
        guard let c = URLComponents(string: s), let host = c.host, !host.isEmpty,
              c.scheme == "http" || c.scheme == "https" else { return nil }
        var base = URLComponents()
        base.scheme = c.scheme
        base.host = host
        base.port = c.port
        guard let url = base.url else { return nil }
        return SavedHub(name: host, url: url)
    }
}
