import BuzzardKit
import Foundation
import Observation
import UIKit

/// The connection to one hub: the latest state, and doing things on the hub. While the hub can't
/// be reached the last state stays on screen, and Bonjour looks for the same hub at a new address.
/// Or, with `local`, a game on this device alone: the same state and actions, with no hub.
@MainActor @Observable
final class HostSession {
    private(set) var hub: SavedHub
    private(set) var state: HostState?
    private(set) var connected = false
    private(set) var problem: String?
    private(set) var policy = ReconnectPolicy()
    /// What the hub said no to, shown as an alert.
    var alert: String?
    /// The round and host this device was last handed over for (`MatchState.handOver`).
    var handedOver: String?
    let art = ThemeArt()
    /// The game's sounds and voice, while this device shows the game (CouchView).
    let sound = CouchSound()

    let local: LocalHub?
    @ObservationIgnored private let voice: DeviceVoice?
    @ObservationIgnored private var connection: HubConnection?
    @ObservationIgnored private var task: Task<Void, Never>?
    @ObservationIgnored private let finder = MovedHubFinder()
    @ObservationIgnored private var sending: [(action: HubAction, since: Date)] = []

    /// This device's key, when it's paired to host this hub.
    @ObservationIgnored private lazy var key = HostKeys.load(for: hub)

    var api: HubAPI { HubAPI(base: hub.url, key: key) }
    var palette: Palette { .forTheme(local?.store.theme?.id ?? state?.hub.theme?.id, banner: nil) }
    var gameRunning: Bool { connected && state.map { HostScreen($0.game).playing } == true }

    init(hub: SavedHub) {
        self.hub = hub
        (local, voice) = (nil, nil)
    }

    /// Playing on this device alone, with the games and names in `store`.
    init(store: LocalStore) {
        hub = SavedHub(name: "this \(UIDevice.current.model)", url: URL(fileURLWithPath: "/"))
        let local = LocalHub(store: store), voice = DeviceVoice()
        (self.local, self.voice) = (local, voice)
        local.voice = voice
        local.changed = { [weak self] s in
            guard let self else { return }
            self.state = s
            self.art.update(theme: s.hub.theme, boot: s.hub.boot, base: self.hub.url)
            self.sound.update(s.hub, base: self.hub.url)
        }
    }

    /// Ends the game on this device, back to the list.
    func close() {
        local?.close()
        state = nil
        sound.reset()
    }

    /// A session that shows `state` and never connects, for previews.
    init(hub: SavedHub, state: HostState) {
        self.hub = hub
        self.state = state
        (local, voice) = (nil, nil)
        connected = true
        task = Task {}
    }

    func start() {
        if let local {
            connected = true
            art.update(theme: local.store.theme, boot: "local", base: hub.url)
            if let state { sound.update(state.hub, base: hub.url) }
            return
        }
        guard task == nil else { return }
        let conn = HubConnection(base: hub.url, page: "host", key: key)
        connection = conn
        sound.reading.onFetched = { [weak conn] in conn?.gotAudio($0, fetched: $1) }
        task = Task { [weak self] in
            for await update in conn.hostStates() {
                guard let self, !Task.isCancelled else { return }
                switch update {
                case .state(let s):
                    self.state = s
                    self.art.update(theme: s.hub.theme, boot: s.hub.boot, base: self.hub.url)
                    self.sound.update(s.hub, base: self.hub.url)
                    self.connected = true
                    self.problem = nil
                    self.policy.connected()
                    self.finder.stop()
                case .disconnected(let why):
                    self.sound.reset()
                    self.connected = false
                    self.problem = why
                    self.policy.failed()
                    self.finder.look(for: self.hub) { [weak self] in self?.move(to: $0) }
                case .roundTrip:
                    break
                }
            }
        }
    }

    func stop() {
        task?.cancel()
        task = nil
        connection?.stop()
        connection = nil
        connected = false
        sound.reset()
        finder.stop()
    }

    private func move(to url: URL) {
        guard !connected else { return }
        stop()
        hub.url = url
        SavedHub.save(hub)
        policy = ReconnectPolicy()
        start()
    }

    // MARK: pairing (only when the hub lets only paired phones host)

    /// Pairs this device with the code on the TV: nil, or what went wrong.
    func pair(code: String) async -> String? {
        await run(quiet: true) { [name = Self.deviceName] in
            let new = try await $0.pair(code: code, name: name)
            await self.use(new)
        }
    }

    /// Lets only paired phones host (which pairs this one), or everyone.
    func onlyPairedPhones(_ on: Bool) async -> String? {
        await run(quiet: true) { [name = Self.deviceName] in
            if let new = try await $0.onlyPairedPhones(on, name: name) { await self.use(new) }
        }
    }

    private static var deviceName: String { UIDevice.current.name }

    private func use(_ new: String) {
        key = new
        HostKeys.save(new, for: hub)
        guard task != nil else { return }
        stop()                              // the live connection opens again, now with the key
        start()
    }

    // MARK: doing things

    /// Sends an action; a refusal shows as an alert. A second tap on the same button while the
    /// first is on its way is ignored (it would only be refused), except for score changes. After two
    /// seconds the first may be stuck, so a tap counts again.
    func act(_ a: HubAction) {
        let now = Date()
        guard a.name == "adjust" || !sending.contains(where: { $0.action == a && now.timeIntervalSince($0.since) < 2 }) else { return }
        sending.append((a, now))
        Task {
            _ = await send(a)
            sending.removeAll { $0.action == a && $0.since == now }
        }
    }

    /// A finger on a buzz pad, at the touch's own time.
    func press(_ player: String, at: TimeInterval) { local?.press(player, at: Int(at * 1e9)) }

    /// The same, for controls that need to know whether it worked.
    func send(_ a: HubAction) async -> Bool {
        if let local {
            do { try local.act(a); return true } catch { alert = error.localizedDescription; return false }
        }
        return await run { try await $0.act(a) } == nil
    }

    /// Any call to the hub: returns what went wrong, and shows it as an alert unless `quiet`
    /// (screens on top of the main one show it themselves).
    @discardableResult
    func run(quiet: Bool = false, _ call: @Sendable (HubAPI) async throws -> Void) async -> String? {
        do {
            try await call(api)
            return nil
        } catch is CancellationError {
            return nil
        } catch {
            if !quiet { alert = error.localizedDescription }
            return error.localizedDescription
        }
    }
}
