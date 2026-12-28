import BuzzardKit
import Foundation
import Observation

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
    @ObservationIgnored private let finder = MovedHubFinder()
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
        if frame.buzzTest != nil { return true }
        switch frame.screen {
        case .title, .done, .ladderTitle, .ladderDone: return false
        default: return true
        }
    }

    func start() {
        guard task == nil, !preview else { return }
        let conn = HubConnection(base: hub.url)
        connection = conn
        reading.onFetched = { [weak conn] in conn?.gotAudio($0, fetched: $1) }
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

    private func lookForMovedHub() {
        finder.look(for: hub) { [weak self] new in
            guard let self, !self.connected else { return }
            self.stop()
            self.hub.url = new
            SavedHub.save(self.hub)
            self.policy = ReconnectPolicy()
            self.start()
        }
    }

    private func stopLooking() { finder.stop() }
}
