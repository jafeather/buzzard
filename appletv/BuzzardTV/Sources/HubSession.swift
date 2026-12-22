import BuzzardKit
import Foundation
import Observation

/// The hub the TV shows, remembered in UserDefaults so the picker only appears on first launch
/// (and when the Menu button goes back to it).
struct SavedHub: Codable, Equatable {
    var name: String            // "Buzzard on buzzard", or the address typed in
    var url: URL                // http(s)://<hub>
    /// The hub's Bonjour TXT `id`, when it was picked from the list: lets the TV follow it to a
    /// new address. Nil for an address typed by hand.
    var id: String? = nil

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

/// One hub connection: the latest frame (screen, header, scores), whether the socket is up,
/// and what the debug overlay shows. While the hub can't be reached, the last frame stays on
/// screen under a banner, and Bonjour looks for the same hub at a new address.
@MainActor @Observable
final class HubSession {
    private(set) var hub: SavedHub
    private(set) var frame: TVFrame?
    private(set) var connected = false
    private(set) var problem: String?
    private(set) var policy = ReconnectPolicy()
    private(set) var latency = Latency()
    private(set) var statesReceived = 0
    private(set) var lastState: Date?
    let art = ThemeArt()
    let reading = ReadingAudio()

    @ObservationIgnored private let events = EventPlayer { SoundBank.shared.play($0) }
    @ObservationIgnored private lazy var reader = ReadPlayer { [weak self] action in
        guard let self else { return }
        self.reading.handle(action, base: self.hub.url)
    }
    @ObservationIgnored private var connection: HubConnection?
    @ObservationIgnored private var task: Task<Void, Never>?
    @ObservationIgnored private var discovery: HubDiscovery?
    @ObservationIgnored private var preview = false

    init(hub: SavedHub) { self.hub = hub }

    /// A session that never connects and shows `state`, for previews.
    init(hub: SavedHub, state: HubState) {
        self.hub = hub
        frame = TVFrame.from(state)
        connected = true
        preview = true
    }

    /// A game is on (started, not over): keep the screensaver away.
    var gameRunning: Bool {
        guard connected, let frame else { return false }
        switch frame.screen {
        case .title, .done, .ladderTitle, .ladderDone: return false
        default: return true
        }
    }

    func start() {
        guard task == nil, !preview else { return }
        let conn = HubConnection(base: hub.url)
        connection = conn
        task = Task { [weak self] in
            for await update in conn.states() {
                guard let self else { return }
                switch update {
                case .state(let s):
                    self.frame = TVFrame.from(s)
                    self.events.update(s)
                    self.reader.update(s)
                    self.art.update(theme: s.theme, boot: s.boot, base: self.hub.url)
                    SoundBank.shared.prepare(s.theme?.id ?? "classic")
                    self.connected = true
                    self.problem = nil
                    self.policy.connected()
                    self.statesReceived += 1
                    self.lastState = Date()
                    self.stopLooking()
                case .disconnected(let why):
                    self.events.reset()                 // no replaying the last sound on reconnect
                    self.reader.reset()
                    self.connected = false
                    self.problem = why
                    self.policy.failed()
                    self.lookForMovedHub()
                case .roundTrip(let rtt):
                    self.latency.add(rtt)
                }
            }
        }
    }

    func stop() {
        reading.stop()
        task?.cancel()
        task = nil
        connection?.stop()
        connection = nil
        stopLooking()
    }

    /// Bonjour, while disconnected: the same hub (by id) at another address?
    private func lookForMovedHub() {
        guard discovery == nil, hub.id != nil else { return }
        let d = HubDiscovery()
        discovery = d
        d.start { [weak self] list in
            Task { @MainActor in await self?.check(list) }
        }
    }

    private func check(_ list: [HubDiscovery.Found]) async {
        guard !connected, let id = hub.id, let f = list.first(where: { $0.txt["id"] == id }) else { return }
        var url = f.preferredURL
        if url == nil { url = await HubDiscovery.resolve(f) }
        guard !connected, let new = ReconnectPolicy.moved(id: id, current: hub.url, found: [(id, url)]) else { return }
        stop()
        hub.url = new
        SavedHub.save(hub)
        policy = ReconnectPolicy()
        start()
    }

    private func stopLooking() {
        discovery?.stop()
        discovery = nil
    }
}
