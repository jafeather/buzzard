#if canImport(Network)
import Foundation
import Network

/// Finds hubs on the local network by their Bonjour announcement (_buzzard._tcp).
/// Each found hub is reported with its Bonjour name; resolve it with `HubDiscovery.resolve`.
public final class HubDiscovery: @unchecked Sendable {
    public struct Found: Hashable, Sendable {
        public let name: String                 // "Buzzard on buzzard"
        public let endpoint: NWEndpoint
        public let txt: [String: String]        // id=…, https=https://s1.example.com
        /// The address to connect to: the HTTPS name when the hub has one.
        public var preferredURL: URL? { txt["https"].flatMap(URL.init(string:)) }
    }

    private var browser: NWBrowser?
    public init() {}

    /// Calls `update` with the current list whenever it changes.
    public func start(_ update: @escaping @Sendable ([Found]) -> Void) {
        let b = NWBrowser(for: .bonjourWithTXTRecord(type: "_buzzard._tcp", domain: nil), using: .tcp)
        b.browseResultsChangedHandler = { results, _ in
            let found = results.compactMap { r -> Found? in
                guard case let .service(name, _, _, _) = r.endpoint else { return nil }
                var txt: [String: String] = [:]
                if case let .bonjour(record) = r.metadata { txt = record.dictionary }
                return Found(name: name, endpoint: r.endpoint, txt: txt)
            }
            update(found.sorted { $0.name < $1.name })
        }
        b.start(queue: .main)
        browser = b
    }

    public func stop() { browser?.cancel(); browser = nil }

    /// Where to connect: the hub's HTTPS name if it answers there, else its http:// address on the
    /// LAN. (A name can fail where the LAN works: no internet, or a router that won't look up
    /// names with a home address.) Nil when neither answers.
    public static func resolve(_ f: Found, timeout: TimeInterval = 5) async -> URL? {
        if let u = f.preferredURL, await HubAPI(base: u).answers() { return u }
        return await withCheckedContinuation { cont in
            let conn = NWConnection(to: f.endpoint, using: .tcp)
            let once = Once()
            let finish: @Sendable (URL?) -> Void = { u in
                guard once.first() else { return }
                conn.cancel()
                cont.resume(returning: u)
            }
            conn.stateUpdateHandler = { state in
                if case .ready = state, case let .hostPort(host, port)? = conn.currentPath?.remoteEndpoint {
                    var h = "\(host)"
                    if let pct = h.firstIndex(of: "%") { h = String(h[..<pct]) }      // drop the IPv6 zone
                    if h.contains(":") { h = "[\(h)]" }
                    finish(URL(string: "http://\(h):\(port.rawValue)"))
                } else if case .failed = state { finish(nil) }
            }
            conn.start(queue: .main)
            DispatchQueue.main.asyncAfter(deadline: .now() + timeout) { finish(nil) }
        }
    }
}
/// True the first time only (resumes a continuation exactly once).
private final class Once: @unchecked Sendable {
    private let lock = NSLock()
    private var done = false
    func first() -> Bool { lock.lock(); defer { lock.unlock() }; if done { return false }; done = true; return true }
}
#endif
