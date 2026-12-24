#if DEBUG
import BuzzardKit
import Foundation

/// The real hub states in appletv/Fixtures, for previews and `-fixture <name>` in the Simulator.
/// They're read from the source tree (previews and the Simulator run on the Mac), so they never
/// ship in the app.
enum Fixtures {
    static let dir = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Fixtures")

    static let hub = SavedHub(name: "Buzzard on buzzard", url: URL(string: "http://buzzard.local")!)

    /// "01-title" … "26-ladder-done", in order.
    static var names: [String] {
        ((try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? [])
            .filter { $0.hasSuffix(".json") }.map { String($0.dropLast(5)) }.sorted()
    }

    /// "03-board", or just "board".
    static func data(_ name: String) -> Data? {
        let files = (try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []
        guard let file = files.first(where: { $0 == "\(name).json" || $0.dropFirst(3) == "\(name).json" }) else { return nil }
        return try? Data(contentsOf: dir.appendingPathComponent(file))
    }

    static func load(_ name: String) -> HubState? { data(name).flatMap { try? HubState.decode($0) } }

    static func screen(_ name: String) -> Screen? { load(name).map(Screen.from) }
}
#endif
