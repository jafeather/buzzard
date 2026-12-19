import BuzzardKit
import SwiftUI

@main
struct BuzzardTVApp: App {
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
        .preferredColorScheme(.dark)
    }

    private func choose(_ hub: SavedHub?) {
        session?.stop()
        SavedHub.save(hub)
        session = hub.map(HubSession.init(hub:))
    }
}

/// "Connecting to …" until the hub's first state arrives (or after a drop), then the screen.
struct GameView: View {
    let session: HubSession

    var body: some View {
        Group {
            if session.connected, let screen = session.screen {
                ScreenView(screen: screen)
                    .accessibilityElement(children: .contain)
                    .accessibilityIdentifier("game")
            } else {
                ConnectingView(hub: session.hub, problem: session.problem)
            }
        }
        .task { session.start() }
    }
}

struct ScreenView: View {
    let screen: Screen

    var body: some View {
        switch screen {
        case let .board(categories, picker):
            BoardView(categories: categories, picker: picker)
        default:
            PlaceholderView(name: screen.name)
        }
    }
}

extension Screen {
    /// The screen's name, for the placeholder until section 3 draws them all.
    var name: String {
        switch self {
        case .title: "Title"
        case .board: "Board"
        case .clue: "Clue"
        case .dailyDouble: "Daily Double"
        case .finalCategory: "Final category"
        case .finalClue: "Final clue"
        case .done: "Game over"
        }
    }
}

struct PlaceholderView: View {
    let name: String

    var body: some View {
        VStack(spacing: 30) {
            Image("Logo").resizable().scaledToFit().frame(width: 500)
            Text(name.uppercased()).font(.display(90)).foregroundStyle(Color.gold).inkShadow(6)
            Text("This screen is coming soon. The board is ready.")
                .font(.body(32)).foregroundStyle(Color.cream.opacity(0.8))
        }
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
