import Foundation

/// What to do while the hub can't be reached. HubConnection keeps retrying by itself; after
/// three failed tries in a row the TV offers the hub picker. And when Bonjour sees the same hub
/// (same `id`) at a new address, for example after its DHCP lease changed, the app switches to
/// it without asking.
public struct ReconnectPolicy: Sendable, Equatable {
    public static let offerAfter = 3
    public private(set) var failures = 0

    public init() {}

    public mutating func connected() { failures = 0 }
    public mutating func failed() { failures += 1 }

    public var offerPicker: Bool { failures >= Self.offerAfter }

    /// The new address of the hub this TV knows, if Bonjour found it somewhere else.
    /// `found` pairs each hub's TXT `id` with its address.
    public static func moved(id: String?, current: URL, found: [(id: String?, url: URL?)]) -> URL? {
        guard let id else { return nil }                       // typed by hand: no id to match
        for f in found where f.id == id {
            if let url = f.url, url != current { return url }
        }
        return nil
    }
}
