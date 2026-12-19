import BuzzardKit
import SwiftUI

@main
struct BuzzardTVApp: App {
    init() {
        // Avatars come from the hub; keep them on disk so a reconnect doesn't refetch them.
        URLCache.shared = URLCache(memoryCapacity: 20 << 20, diskCapacity: 100 << 20)
    }

    var body: some Scene {
        WindowGroup { RootView() }
    }
}

/// The hub picker until a hub is chosen, then the game. Menu on the game goes back to the picker.
struct RootView: View {
    @State private var session: HubSession?

    init() {
        #if DEBUG
        // `-fixture 03-board` shows a fixture without a hub (Simulator screenshots).
        if let name = UserDefaults.standard.string(forKey: "fixture"), let state = Fixtures.load(name) {
            _session = State(initialValue: HubSession(hub: Fixtures.hub, state: state))
            return
        }
        // `-connect http://localhost:8765` goes straight to a hub (a local simulator hub).
        if let typed = UserDefaults.standard.string(forKey: "connect"), let hub = SavedHub.from(typed: typed) {
            _session = State(initialValue: HubSession(hub: hub))
            return
        }
        #endif
        _session = State(initialValue: SavedHub.load().map(HubSession.init(hub:)))
    }

    var body: some View {
        ZStack {
            StageBackground()
            if let session {
                GameView(session: session)
                    .id(ObjectIdentifier(session))
                    // Menu only reaches a view that holds focus; the game has no buttons.
                    .focusable()
                    .focusEffectDisabled()
                    .onExitCommand { choose(nil) }
            } else {
                HubPickerView { choose($0) }
            }
        }
        .environment(\.colors, ThemeColors(session?.frame?.palette ?? .classic))
        .environment(\.art, session?.art)
        .preferredColorScheme(.dark)
    }

    private func choose(_ hub: SavedHub?) {
        session?.stop()
        SavedHub.save(hub)
        session = hub.map(HubSession.init(hub:))
    }
}

/// "Connecting to …" until the hub's first state arrives (or after a drop), then the game.
struct GameView: View {
    let session: HubSession

    var body: some View {
        Group {
            if session.connected, let frame = session.frame {
                TVView(frame: frame)
                    .environment(\.hubBase, session.hub.url)
                    .accessibilityElement(children: .contain)
                    .accessibilityIdentifier("game")
            } else {
                ConnectingView(hub: session.hub, problem: session.problem)
            }
        }
        .task { session.start() }
    }
}

#if DEBUG
/// Every fixture through the whole app path (Screen.from, then the view for that screen).
#Preview("Every fixture") {
    TabView {
        ForEach(Fixtures.names, id: \.self) { name in
            ZStack {
                StageBackground()
                if let state = Fixtures.load(name) {
                    GameView(session: HubSession(hub: Fixtures.hub, state: state))
                }
            }
            .tabItem { Text(name) }
        }
    }
}
#endif
