import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking          // so the tests also run on Linux
#endif

/// Keeps a WebSocket open to a hub's /ws and turns each message into a `HubState` (or, for the
/// host app, a `HostState`). Reconnects by itself (1 s, then backing off to 10 s). Use `states()`
/// or `hostStates()` from a SwiftUI task.
public final class HubConnection: @unchecked Sendable {
    public let base: URL                          // http(s)://<hub>
    /// Which screen this is, for the hub's count of connected screens: "tv" or "host".
    public let page: String
    /// The device's key, when it's paired to host (`HubAPI.pair`).
    private let key: String?
    private var task: URLSessionWebSocketTask?
    private let session: URLSession
    private var stopped = false

    public init(base: URL, page: String = "tv", key: String? = nil, session: URLSession = .shared) {
        self.base = base
        self.page = page
        self.key = key
        self.session = session
    }

    /// ws(s)://<hub>/ws?page=<page>&audio=apple (it can say when it has the game's audio)
    public var socketURL: URL {
        var c = URLComponents(url: base, resolvingAgainstBaseURL: false)!
        c.scheme = (c.scheme == "https") ? "wss" : "ws"
        c.path = "/ws"
        c.queryItems = [URLQueryItem(name: "page", value: page), URLQueryItem(name: "audio", value: "apple")]
        return c.url!
    }

    var request: URLRequest {
        var r = URLRequest(url: socketURL)
        if let key { r.setValue("Bearer \(key)", forHTTPHeaderField: "Authorization") }
        return r
    }

    /// An asset path from the state (e.g. "/static/img/logo.webp") as a full URL on this hub.
    public func url(_ path: String) -> URL? { URL(string: path, relativeTo: base)?.absoluteURL }

    /// A state, a drop (while it reconnects), or a ping's round trip.
    public enum Feed<State: Sendable>: Sendable { case state(State), disconnected(String), roundTrip(TimeInterval) }
    public typealias Update = Feed<HubState>

    /// How often to ping the hub, for `Latency`.
    public var pingEvery: TimeInterval = 5

    /// How long the first try may take until the hub's first message; each further try gets twice as
    /// long, up to 30 s, so a slow network or device still gets through. The system's own limit is a
    /// minute, which looks like a hung app when the first packets get lost.
    public var giveUpAfter: TimeInterval = 8

    /// Every state the hub sends, a `.disconnected` for each failed try while it reconnects, and
    /// a `.roundTrip` every `pingEvery` seconds.
    public func states() -> AsyncStream<Update> { feed { try? HubState.decode($0) } }

    /// The same, with everything the host needs.
    public func hostStates() -> AsyncStream<Feed<HostState>> { feed { try? HostState.decode($0) } }

    private func feed<State: Sendable>(_ decode: @escaping @Sendable (Data) -> State?) -> AsyncStream<Feed<State>> {
        AsyncStream { cont in
            let loop = Task { [weak self] in
                var delay: UInt64 = 1, patience = self?.giveUpAfter ?? 0
                while let self, !self.stopped, !Task.isCancelled {
                    let t = self.session.webSocketTask(with: self.request)
                    self.task = t
                    t.resume()
                    let every = self.pingEvery
                    let pinger = Task {
                        while !Task.isCancelled {
                            try? await Task.sleep(nanoseconds: UInt64(every * 1_000_000_000))
                            let start = Date()
                            t.sendPing { error in
                                if error == nil { cont.yield(.roundTrip(Date().timeIntervalSince(start))) }
                            }
                        }
                    }
                    do {
                        var first: URLSessionWebSocketTask.Message? = try await Self.first(t, within: patience)
                        while true {
                            let msg: URLSessionWebSocketTask.Message
                            if let f = first { msg = f; first = nil } else { msg = try await t.receive() }
                            let data: Data
                            switch msg {
                            case .string(let s): data = Data(s.utf8)
                            case .data(let d): data = d
                            @unknown default: continue
                            }
                            if let state = decode(data) {
                                delay = 1; patience = self.giveUpAfter
                                cont.yield(.state(state))
                            }
                        }
                    } catch {
                        cont.yield(.disconnected(error.localizedDescription))
                    }
                    pinger.cancel()
                    t.cancel(with: .goingAway, reason: nil)
                    try? await Task.sleep(nanoseconds: delay * 1_000_000_000)
                    delay = min(delay * 2, 10); patience = min(patience * 2, max(30, self.giveUpAfter))
                }
                cont.finish()
            }
            cont.onTermination = { _ in loop.cancel() }
        }
    }

    /// The first message, or an error once `limit` has passed. It doesn't wait for a cancelled
    /// task to report back, because one that is still connecting may not.
    private static func first(_ t: URLSessionWebSocketTask, within limit: TimeInterval) async throws -> URLSessionWebSocketTask.Message {
        try await withCheckedThrowingContinuation { cont in
            let race = Race(cont)
            Task {
                do { race.end(.success(try await t.receive())) } catch { race.end(.failure(error)) }
            }
            DispatchQueue.global().asyncAfter(deadline: .now() + limit) { race.end(.failure(NoAnswer())) }
        }
    }

    /// Tells the hub how many of the game's readings are here, for the `audio.confirm` it sent.
    public func gotAudio(_ token: String, fetched: Int) {
        task?.send(.string(Self.gotAudioMessage(token, fetched: fetched))) { _ in }     // only for its stats
    }

    static func gotAudioMessage(_ token: String, fetched: Int) -> String {
        struct Message: Encodable { struct Audio: Encodable { let token: String; let fetched: Int }; let audio: Audio }
        let data = (try? JSONEncoder().encode(Message(audio: .init(token: token, fetched: fetched)))) ?? Data()
        return String(decoding: data, as: UTF8.self)
    }

    public func stop() {
        stopped = true
        task?.cancel(with: .goingAway, reason: nil)
    }
}

/// The hub accepted nothing, or said nothing, within the time a try may take.
private struct NoAnswer: LocalizedError {
    var errorDescription: String? { "The hub didn't answer in time." }
}

/// Resumes a continuation with whichever comes first.
private final class Race<T>: @unchecked Sendable {
    private let lock = NSLock()
    private var cont: CheckedContinuation<T, Error>?
    init(_ cont: CheckedContinuation<T, Error>) { self.cont = cont }
    func end(_ r: Result<T, Error>) {
        lock.lock()
        let c = cont
        cont = nil
        lock.unlock()
        c?.resume(with: r)
    }
}
