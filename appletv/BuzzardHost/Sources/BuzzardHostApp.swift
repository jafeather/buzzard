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

/// With the Buzzard's buttons, or with this device alone.
enum PlayMode: String {
    case buzzers, alone

    @MainActor var title: String { self == .buzzers ? "Buzzer game" : "\(UIDevice.current.model) only" }
    @MainActor var about: String {
        self == .buzzers ? "With the Buzzard and its colored buttons. Host from here, on a TV or on this \(UIDevice.current.model)."
            : UIDevice.current.userInterfaceIdiom == .pad ? "Quiz Ladder, or a board game with buzz pads on the screen. No Buzzard and no Wi-Fi needed."
            : "Quiz Ladder, all on this \(UIDevice.current.model). No Buzzard and no Wi-Fi needed."
    }
}

extension EnvironmentValues {
    /// Goes to another way of playing; nil: back to the choice.
    @Entry var changeMode: @MainActor (PlayMode?) -> Void = { _ in }
    /// Games, names and results kept on this device.
    @Entry var localStore: LocalStore?
}

/// How to play, then the hub picker until a hub is chosen, then the host's screens.
struct RootView: View {
    @State private var mode: PlayMode?
    @State private var session: HostSession?
    @State private var store: LocalStore
    @State private var intro = IntroView.shouldPlay
    @Environment(\.scenePhase) private var scenePhase

    init() {
        let defaults = UserDefaults.standard
        var folder = "Local"
        #if DEBUG
        // `-local test` keeps a test's games and results away from the real ones, and starts empty.
        if let test = defaults.string(forKey: "local") { folder = "Local-\(test)" }
        #endif
        let root = URL.applicationSupportDirectory.appending(path: folder)
        #if DEBUG
        if folder != "Local", defaults.bool(forKey: "fresh") { try? FileManager.default.removeItem(at: root) }
        #endif
        let store = LocalStore(root: root, builtin: Bundle.main.url(forResource: "games", withExtension: nil),
                               themes: Bundle.main.url(forResource: "themes", withExtension: nil),
                               boards: UIDevice.current.userInterfaceIdiom == .pad)
        #if DEBUG
        if folder != "Local" { store.themeChoice = "classic" }      // snow makes GitHub's simulators too slow to test
        #endif
        _store = State(initialValue: store)
        #if DEBUG
        // `-connect http://localhost:8765` goes straight to a hub (a local simulator hub).
        if let typed = defaults.string(forKey: "connect"), let hub = SavedHub.from(typed: typed) {
            _mode = State(initialValue: .buzzers)
            _session = State(initialValue: HostSession(hub: hub))
            return
        }
        #endif
        let mode = defaults.string(forKey: "mode").flatMap(PlayMode.init(rawValue:))
        _mode = State(initialValue: mode)
        _session = State(initialValue: Self.session(mode, store))
    }

    private static func session(_ mode: PlayMode?, _ store: LocalStore) -> HostSession? {
        switch mode {
        case .buzzers: SavedHub.load().map { HostSession(hub: $0) }
        case .alone: HostSession(store: store)
        case nil: nil
        }
    }

    var body: some View {
        Group {
            if let session {
                Group {
                    if session.local != nil { LocalView(session: session, store: store) }
                    else { HostView(session: session) { choose(nil) } }
                }
                .id(ObjectIdentifier(session))
                .environment(session)
                .environment(\.hubBase, session.hub.url)
            } else if mode == .buzzers {
                HubPickerView { choose($0) }
            } else {
                ModeView()
            }
        }
        .accessibilityHidden(intro)
        .overlay {
            if intro { IntroView(timeline: .short, gameRunning: session?.gameRunning == true) { intro = false } }
        }
        .environment(\.changeMode, { change($0) })
        .environment(\.localStore, store)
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
        session = hub.map { HostSession(hub: $0) }
    }

    private func change(_ new: PlayMode?) {
        session?.stop()
        session?.close()
        mode = new
        if UserDefaults.standard.string(forKey: "local") == nil {       // a test leaves the real choice alone
            UserDefaults.standard.set(new?.rawValue, forKey: "mode")
        }
        session = Self.session(new, store)
    }
}

/// The first screen: two ways to play. The app remembers the choice.
private struct ModeView: View {
    @Environment(\.colors) private var t
    @Environment(\.changeMode) private var changeMode

    var body: some View {
        ScrollView {
            VStack(spacing: 22) {
                Image("Logo").resizable().scaledToFit().frame(maxWidth: 320)
                Text("How do you want to play?").font(.lilita(26)).foregroundStyle(t.gold)
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 20) { cards }.frame(minWidth: 620)
                    VStack(spacing: 20) { cards }
                }
            }
            .frame(maxWidth: 820)
            .padding(24)
            .frame(maxWidth: .infinity)
        }
        .scrollBounceBehavior(.basedOnSize)
        .defaultScrollAnchor(.center)
        .foregroundStyle(t.cream)
        .background(t.night.ignoresSafeArea())
    }

    @ViewBuilder private var cards: some View {
        card(.buzzers, "dot.radiowaves.left.and.right", t.gold)
        card(.alone, UIDevice.current.userInterfaceIdiom == .pad ? "ipad.landscape" : "iphone", t.zap)
    }

    private func card(_ mode: PlayMode, _ icon: String, _ color: Color) -> some View {
        let shape = RoundedRectangle(cornerRadius: 22)
        return Button { changeMode(mode) } label: {
            VStack(spacing: 12) {
                Image(systemName: icon).font(.system(size: 46, weight: .bold))
                Text(mode.title).font(.lilita(30))
                Text(mode.about).font(.nunito(16, bold: true)).multilineTextAlignment(.center)
            }
            .foregroundStyle(Color.ink)
            .padding(22)
            .frame(maxWidth: .infinity, minHeight: 210)
            .background(color, in: shape)
            .overlay(shape.strokeBorder(Color.ink, lineWidth: 3))
            .background(shape.fill(Color.ink).offset(y: 6))
            .contentShape(shape)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(mode.title)
        .accessibilityHint(mode.about)
    }
}

extension View {
    /// What the hub (or the game on this device) said no to.
    func showsProblems(of session: HostSession) -> some View {
        alert("That didn't work", isPresented: Binding(get: { session.alert != nil }, set: { if !$0 { session.alert = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(session.alert ?? "")
        }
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
        Group {
            if session.state?.needsPairing == true {
                PairView(session: session, leave: leave)
            } else if let state = session.state, couch {
                CouchView(state: state, chooseGame: { tab = .games; choosing = true; couch = false }, leave: { couch = false })
                    .safeAreaInset(edge: .top, spacing: 0) {
                        if !session.connected { ReconnectBar(session: session, leave: leave) }
                    }
            } else if let m = session.state?.game.match, let round = m.handOver, session.handedOver != round {
                HandOverView(match: m) { session.handedOver = round }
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
        .showsProblems(of: session)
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
    @Environment(\.changeMode) private var changeMode

    var body: some View {
        VStack(spacing: 18) {
            Image("Logo").resizable().scaledToFit().frame(maxWidth: 260)
            ProgressView()
            Text("Connecting to \(session.hub.name)…").font(.lilita(22)).multilineTextAlignment(.center)
            Text(session.hub.url.absoluteString).foregroundStyle(t.zap)
            if let problem = session.problem {
                Text(problem).font(.nunito(14)).foregroundStyle(t.muted).multilineTextAlignment(.center)
                Text("Is the hub on, and this device on the same Wi-Fi? If you turned off Local Network for Buzzard, turn it on in the Settings app.")
                    .font(.nunito(14)).foregroundStyle(t.muted).multilineTextAlignment(.center)
            }
            VStack(spacing: 12) {
                Button("Choose another hub", action: leave).buttonStyle(.chunky())
                Button("Play \(PlayMode.alone.title)") { changeMode(.alone) }.buttonStyle(.chunky())
            }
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
