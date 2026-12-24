import BuzzardKit
import Foundation

/// Bonjour, while the connection is down: does the same hub (by its id) answer at another address?
/// For example after its DHCP lease changed, or when its HTTPS name can't be looked up.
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
                // Again until it's found: a hub that's starting up announces itself before it answers.
                // stop() means the connection came back by itself.
                while let self, self.discovery === d {
                    let url = await HubDiscovery.resolve(f)
                    guard self.discovery === d else { return }
                    if let new = ReconnectPolicy.moved(id: id, current: hub.url, found: [(id, url)]) {
                        self.stop()
                        return moved(new)
                    }
                    try? await Task.sleep(for: .seconds(5))
                }
            }
        }
    }

    func stop() {
        discovery?.stop()
        discovery = nil
    }
}
