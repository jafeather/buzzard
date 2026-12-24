import BuzzardKit
import Foundation

/// Bonjour, while the connection is down: is the same hub (by its id) at another address now?
/// For example after its DHCP lease changed.
@MainActor
final class MovedHubFinder {
    private var discovery: HubDiscovery?

    /// Calls `moved` with the new address. Does nothing for an address typed by hand (no id).
    func look(for hub: SavedHub, moved: @escaping @MainActor (URL) -> Void) {
        guard discovery == nil, let id = hub.id else { return }
        let d = HubDiscovery()
        discovery = d
        d.start { [weak self] list in
            Task { @MainActor in
                guard let f = list.first(where: { $0.txt["id"] == id }) else { return }
                var url = f.preferredURL
                if url == nil { url = await HubDiscovery.resolve(f) }
                // stop() while resolving means the connection came back by itself.
                guard let self, self.discovery === d,
                      let new = ReconnectPolicy.moved(id: id, current: hub.url, found: [(id, url)]) else { return }
                self.stop()
                moved(new)
            }
        }
    }

    func stop() {
        discovery?.stop()
        discovery = nil
    }
}
