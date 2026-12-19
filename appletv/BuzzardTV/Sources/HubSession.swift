import BuzzardKit
import Foundation
import Observation

/// The hub the TV shows, remembered in UserDefaults so the picker only appears on first launch
/// (and when the Menu button goes back to it).
struct SavedHub: Codable, Equatable {
    var name: String            // "Buzzard on buzzard", or the address typed in
    var url: URL                // http(s)://<hub>

    private static let key = "hub"

    static func load() -> SavedHub? {
        UserDefaults.standard.data(forKey: key).flatMap { try? JSONDecoder().decode(SavedHub.self, from: $0) }
    }

    static func save(_ hub: SavedHub?) {
        if let hub, let data = try? JSONEncoder().encode(hub) {
            UserDefaults.standard.set(data, forKey: key)
        } else {
            UserDefaults.standard.removeObject(forKey: key)
        }
    }

    /// An address typed on the TV: "buzzard.local", "192.168.1.20", "https://s1.example.com".
    /// Without a scheme, LAN names and IPs get http (the hub listens on port 80) and anything
    /// else gets https.
    static func from(typed text: String) -> SavedHub? {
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

/// One hub connection: the latest frame (screen, header, scores), and whether the socket is up.
@MainActor @Observable
final class HubSession {
    let hub: SavedHub
    private(set) var frame: TVFrame?
    private(set) var connected = false
    private(set) var problem: String?

    let art = ThemeArt()
    @ObservationIgnored private let events = EventPlayer { SoundBank.shared.play($0) }
    @ObservationIgnored private var connection: HubConnection?
    @ObservationIgnored private var task: Task<Void, Never>?

    init(hub: SavedHub) { self.hub = hub }

    /// A session that never connects and shows `state`, for previews.
    init(hub: SavedHub, state: HubState) {
        self.hub = hub
        frame = TVFrame.from(state)
        connected = true
    }

    func start() {
        guard task == nil, !connected else { return }
        let conn = HubConnection(base: hub.url)
        connection = conn
        task = Task { [weak self] in
            for await update in conn.states() {
                guard let self else { return }
                switch update {
                case .state(let s):
                    self.frame = TVFrame.from(s)
                    self.events.update(s)
                    self.art.update(theme: s.theme, boot: s.boot, base: self.hub.url)
                    self.connected = true
                    self.problem = nil
                case .disconnected(let why):
                    self.events.reset()                 // no replaying the last sound on reconnect
                    self.connected = false
                    self.problem = why
                }
            }
        }
    }

    func stop() {
        task?.cancel()
        task = nil
        connection?.stop()
        connection = nil
    }
}
