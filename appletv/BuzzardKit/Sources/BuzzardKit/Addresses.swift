import Foundation

/// The hub address the title screen shows and puts in its QR codes (tv.html's shownAddr() and
/// hubAddr()). An Apple TV is like the hub's own TV: tell phones the hub's real address, not
/// however this app happens to reach it.
public struct Addresses: Equatable, Sendable {
    /// What to show, e.g. "s1.example.com" or "buzzard.local".
    public let shown: String
    /// A second way in, when the shown address isn't the IP ("or 192.168.1.20/host").
    public let ip: String?
    public let https: Bool
    /// The hub runs its own setup Wi-Fi: phones join it first, and the title has no Host card.
    public let hotspot: Network.Hotspot?

    public var hostURL: String { "\(https ? "https" : "http")://\(shown)/host" }
    public var connectURL: String { "\(https ? "https" : "http")://\(shown)/connect" }

    /// `base` is the address this app connected to: the fallback, and where a port comes from.
    public init(network n: Network?, base: URL) {
        let port = base.port.map { ":\($0)" } ?? ""
        hotspot = n?.hotspot
        let local: String = {
            if n?.hotspot != nil { return "10.42.0.1" + port }
            if let h = n?.host ?? n?.ip { return h + port }
            return (base.host ?? "buzzard.local") + port
        }()
        if let h = n?.https, n?.hotspot == nil, let host = URL(string: h)?.host {
            shown = host
            https = true
        } else {
            shown = local
            https = false
        }
        let ipAddr = n?.ip.map { $0 + port }
        ip = (ipAddr != nil && !shown.hasPrefix(n!.ip!)) ? ipAddr : nil
    }
}
