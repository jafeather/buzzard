import Foundation

/// Keeps a WebSocket open to a hub's /ws and turns each message into a `HubState`.
/// Reconnects by itself (1 s, then backing off to 10 s). Use `states()` from a SwiftUI task.
public final class HubConnection: @unchecked Sendable {
    public let base: URL                          // http(s)://<hub>
    private var task: URLSessionWebSocketTask?
    private let session: URLSession
    private var stopped = false

    public init(base: URL, session: URLSession = .shared) {
        self.base = base
        self.session = session
    }

    /// ws(s)://<hub>/ws?page=tv
    public var socketURL: URL {
        var c = URLComponents(url: base, resolvingAgainstBaseURL: false)!
        c.scheme = (c.scheme == "https") ? "wss" : "ws"
        c.path = "/ws"
        c.queryItems = [URLQueryItem(name: "page", value: "tv")]
        return c.url!
    }

    /// An asset path from the state (e.g. "/static/img/logo.webp") as a full URL on this hub.
    public func url(_ path: String) -> URL? { URL(string: path, relativeTo: base)?.absoluteURL }

    /// A state, a drop (while it reconnects), or a ping's round trip.
    public enum Update: Sendable { case state(HubState), disconnected(String), roundTrip(TimeInterval) }

    /// How often to ping the hub, for `Latency`.
    public var pingEvery: TimeInterval = 5

    /// Every state the hub sends, a `.disconnected` for each failed try while it reconnects, and
    /// a `.roundTrip` every `pingEvery` seconds.
    public func states() -> AsyncStream<Update> {
        AsyncStream { cont in
            let loop = Task { [weak self] in
                var delay: UInt64 = 1
                while let self, !self.stopped, !Task.isCancelled {
                    let t = self.session.webSocketTask(with: self.socketURL)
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
                        while true {
                            let msg = try await t.receive()
                            let data: Data
                            switch msg {
                            case .string(let s): data = Data(s.utf8)
                            case .data(let d): data = d
                            @unknown default: continue
                            }
                            if let state = try? HubState.decode(data) {
                                delay = 1
                                cont.yield(.state(state))
                            }
                        }
                    } catch {
                        cont.yield(.disconnected(error.localizedDescription))
                    }
                    pinger.cancel()
                    t.cancel(with: .goingAway, reason: nil)
                    try? await Task.sleep(nanoseconds: delay * 1_000_000_000)
                    delay = min(delay * 2, 10)
                }
                cont.finish()
            }
            cont.onTermination = { _ in loop.cancel() }
        }
    }

    public func stop() {
        stopped = true
        task?.cancel(with: .goingAway, reason: nil)
    }
}
