import BuzzardKit
import SwiftUI

@main
struct BuzzardHostApp: App {
    init() {
        // Player pictures and theme art come from the hub; keep them so a reconnect is quick.
        URLCache.shared = URLCache(memoryCapacity: 20 << 20, diskCapacity: 100 << 20)
    }

    var body: some Scene {
        WindowGroup { RootView() }
    }
}

/// The hub picker until a hub is chosen, then the host's screens.
struct RootView: View {
    @State private var session: HostSession?
    @Environment(\.scenePhase) private var scenePhase

    init() {
        #if DEBUG
        // `-connect http://localhost:8765` goes straight to a hub (a local simulator hub).
        if let typed = UserDefaults.standard.string(forKey: "connect"), let hub = SavedHub.from(typed: typed) {
            _session = State(initialValue: HostSession(hub: hub))
            return
        }
        #endif
        _session = State(initialValue: SavedHub.load().map(HostSession.init(hub:)))
    }

    var body: some View {
        Group {
            if let session {
                HostView(session: session) { choose(nil) }
                    .id(ObjectIdentifier(session))
                    .environment(session)
                    .environment(\.hubBase, session.hub.url)
            } else {
                HubPickerView { choose($0) }
            }
        }
        .environment(\.colors, ThemeColors(session?.palette ?? .classic))
        .environment(\.art, session?.art)
        .font(.nunito(16))
        .tint(Color(hex: (session?.palette ?? .classic).gold))
        .preferredColorScheme(.dark)
        // iOS cuts the connection of an app in the background, so close it properly and open a new
        // one on return: what's on screen is then current at once.
        .onChange(of: scenePhase) { _, phase in
            switch phase {
            case .active: session?.start()
            case .background: session?.stop()
            default: break
            }
        }
    }

    private func choose(_ hub: SavedHub?) {
        session?.stop()
        SavedHub.save(hub)
        session = hub.map(HostSession.init(hub:))
    }
}

/// Play, Games and Settings; or the game itself, for playing without a TV.
struct HostView: View {
    enum Tab: String { case play, games, settings }

    let session: HostSession
    let leave: () -> Void
    @State private var tab = Tab.play
    /// This device shows the game to the players, instead of the host's screens.
    @State private var couch = false
    /// The players went to the game list from there: back to them with the game they choose.
    @State private var choosing = false
    @Environment(\.colors) private var t

    var body: some View {
        @Bindable var session = session
        Group {
            if session.state?.needsPairing == true {
                PairView(session: session, leave: leave)
            } else if let state = session.state, couch {
                CouchView(state: state, chooseGame: { tab = .games; choosing = true; couch = false }, leave: { couch = false })
                    .safeAreaInset(edge: .top, spacing: 0) {
                        if !session.connected { ReconnectBar(session: session, leave: leave) }
                    }
            } else if let state = session.state {
                TabView(selection: $tab) {
                    PlayView(state: state, chooseGame: { tab = .games }, showGame: { tab = .play; couch = true })
                        .tabItem { Label("Play", systemImage: "play.circle.fill") }.tag(Tab.play)
                    GamesView(state: state) { couch = choosing; choosing = false; tab = .play }
                        .tabItem { Label("Games", systemImage: "square.grid.2x2.fill") }.tag(Tab.games)
                    SettingsView(state: state, leave: leave)
                        .tabItem { Label("Settings", systemImage: "gearshape.fill") }.tag(Tab.settings)
                }
                .safeAreaInset(edge: .top, spacing: 0) {
                    if !session.connected { ReconnectBar(session: session, leave: leave) }
                }
            } else {
                ConnectingView(session: session, leave: leave)
            }
        }
        .onChange(of: tab) { _, now in if now != .games { choosing = false } }
        .background(t.night.ignoresSafeArea())
        .alert("That didn't work", isPresented: Binding(get: { session.alert != nil }, set: { if !$0 { session.alert = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(session.alert ?? "")
        }
        .task { session.start() }
        // Keep the screen on during a game, and while the players look at it.
        .onChange(of: session.gameRunning || couch, initial: true) { _, on in UIApplication.shared.isIdleTimerDisabled = on }
        .onDisappear { UIApplication.shared.isIdleTimerDisabled = false }
    }
}

/// Until the hub's first state arrives.
private struct ConnectingView: View {
    let session: HostSession
    let leave: () -> Void
    @Environment(\.colors) private var t

    var body: some View {
        VStack(spacing: 18) {
            Image("Logo").resizable().scaledToFit().frame(maxWidth: 260)
            ProgressView()
            Text("Connecting to \(session.hub.name)…").font(.lilita(22)).multilineTextAlignment(.center)
            Text(session.hub.url.absoluteString).foregroundStyle(t.zap)
            if let problem = session.problem {
                Text(problem).font(.nunito(14)).foregroundStyle(t.muted).multilineTextAlignment(.center)
                Text("Is the hub on, and this device on the same Wi-Fi? If you turned off Local Network for Buzzard Host, turn it on in the Settings app.")
                    .font(.nunito(14)).foregroundStyle(t.muted).multilineTextAlignment(.center)
            }
            Button("Choose another hub", action: leave).buttonStyle(.chunky())
                .frame(maxWidth: 300).padding(.top, 8)
        }
        .foregroundStyle(t.cream)
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// A slim bar while the connection is down; the last state stays visible under it.
private struct ReconnectBar: View {
    let session: HostSession
    let leave: () -> Void
    @Environment(\.colors) private var t

    var body: some View {
        HStack(spacing: 10) {
            ProgressView().tint(t.cream)
            Text("Reconnecting to \(session.hub.name)…").font(.nunito(14, bold: true)).lineLimit(1)
            Spacer(minLength: 0)
            if session.policy.offerPicker {
                Button("Other hub", action: leave).font(.nunito(14, bold: true)).foregroundStyle(t.gold)
            }
        }
        .foregroundStyle(t.cream)
        .padding(.horizontal, 14).padding(.vertical, 8)
        .background(Color.ink)
    }
}
