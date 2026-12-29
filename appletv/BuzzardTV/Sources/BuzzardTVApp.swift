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
    @State private var intro = IntroView.shouldPlay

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
                GameView(session: session) { choose(nil) }
                    .id(ObjectIdentifier(session))
            } else {
                HubPickerView { choose($0) }
            }
        }
        // The hub connects behind the intro. Disabled, so the remote's buttons go to the intro.
        .disabled(intro)
        .accessibilityHidden(intro)
        .overlay {
            if intro { IntroView(timeline: .full, gameRunning: session?.gameRunning == true) { intro = false } }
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

/// "Connecting to …" until the hub's first state arrives, then the game. After a drop the last
/// frame stays up under a "Reconnecting" banner. Remote: Menu goes back to the hub picker (after
/// a confirm while connected), Play/Pause shows the connection details.
struct GameView: View {
    let session: HubSession
    let leave: () -> Void
    @State private var confirmLeave = false
    @State private var details = false
    @Environment(\.accessibilityVoiceOverEnabled) private var voiceOver

    var body: some View {
        Group {
            if let frame = session.frame {
                TVView(frame: frame)
                    .environment(\.hubBase, session.hub.url)
                    .accessibilityElement(children: .contain)
                    .accessibilityIdentifier("game")
                    .overlay(alignment: .top) {
                        if !session.connected { ReconnectBanner(hub: session.hub, offerPicker: session.policy.offerPicker) }
                    }
                    .onChange(of: frame.key) { if frame.buzzTest == nil { announce(frame.screen) } }
            } else {
                ConnectingView(hub: session.hub, problem: session.problem)
            }
        }
        .overlay(alignment: .topTrailing) {
            // Read aloud: a speaker while the hub's reading plays.
            if session.reading.speaking {
                Image(systemName: "speaker.wave.2.fill")
                    .font(.system(size: 60)).foregroundStyle(Color.gold)
                    .symbolEffect(.variableColor.iterative, options: .repeating)
                    .shadow(color: .black.opacity(0.6), radius: 10)
                    .padding(.top, 90).padding(.trailing, 20)
                    .transition(.opacity)
            }
        }
        .animation(.easeInOut(duration: 0.2), value: session.reading.speaking)
        .overlay(alignment: .bottomTrailing) {
            if details { DetailsOverlay(session: session).padding(30) }
        }
        .animation(.easeInOut(duration: 0.25), value: session.connected)
        // Menu and Play/Pause only reach a view that holds focus; the game has no buttons.
        .focusable()
        .focusEffectDisabled()
        .onExitCommand {
            if details { details = false }
            else if session.connected { confirmLeave = true }
            else { leave() }
        }
        .onPlayPauseCommand { details.toggle() }
        .alert("Choose another hub?", isPresented: $confirmLeave) {
            Button("Choose another hub", role: .destructive, action: leave)
            Button("Keep playing", role: .cancel) {}
        } message: {
            Text("The game keeps going on \(session.hub.name).")
        }
        .task { session.start() }
        // Keep the screensaver off during a game (started, not over).
        .onChange(of: session.gameRunning, initial: true) { _, on in UIApplication.shared.isIdleTimerDisabled = on }
        .onDisappear { UIApplication.shared.isIdleTimerDisabled = false }
    }

    /// VoiceOver reads each new clue (the TV has no focusable text to read on its own).
    private func announce(_ screen: Screen) {
        guard voiceOver else { return }
        let text: String? = switch screen {
        case let .clue(category, value, _, text, _, _, _, _): "\(category), \(value) dollars. \(text)"
        case let .finalClue(category, text, _, _, _): "Final round, \(category). \(text)"
        case .dailyDouble: "Daily Double"
        case let .ladder(q): q.text
        case let .ladderDone(r): "\(r.seat?.name ?? "You") \(r.seat == nil ? "go" : "goes") home with \(r.takeHome) dollars"
        default: nil
        }
        if let text { AccessibilityNotification.Announcement(text).post() }
    }
}

/// A slim bar across the top while the connection is down; the last screen stays visible.
private struct ReconnectBanner: View {
    let hub: SavedHub
    let offerPicker: Bool

    var body: some View {
        HStack(spacing: 18) {
            ProgressView()
            Text("Reconnecting to \(hub.name)…").font(.body(28, bold: true))
            if offerPicker {
                Text("Press Menu to choose another hub").font(.body(24)).opacity(0.75)
            }
        }
        .foregroundStyle(Color.cream)
        .padding(.horizontal, 30).padding(.vertical, 12)
        .background(Color.ink.opacity(0.92), in: Capsule())
        .overlay(Capsule().strokeBorder(Color.coral, lineWidth: 3))
        .transition(.move(edge: .top).combined(with: .opacity))
    }
}

/// Play/Pause: the hub address, connection state and round-trip times.
private struct DetailsOverlay: View {
    let session: HubSession

    var body: some View {
        let ms = { (t: TimeInterval?) in t.map { "\(Int(($0 * 1000).rounded())) ms" } ?? "–" }
        VStack(alignment: .leading, spacing: 8) {
            Text(session.hub.name).font(.body(28, bold: true))
            Text(session.hub.url.absoluteString).font(.body(24))
            Text(session.connected ? "Connected" : "Reconnecting (\(session.policy.failures) tries)")
                .font(.body(24)).foregroundStyle(session.connected ? Color.zap : Color.coral)
            Text("Round trip: median \(ms(session.latency.median)), p95 \(ms(session.latency.p95))"
                 + " (\(session.latency.samples.count) pings)").font(.body(24))
            TimelineView(.periodic(from: .now, by: 1)) { tl in
                Text("States: \(session.statesReceived), last \(session.lastState.map { "\(Int(tl.date.timeIntervalSince($0)))s ago" } ?? "never")")
                    .font(.body(24))
            }
            Text("Play/Pause to close").font(.body(20)).opacity(0.6)
        }
        .foregroundStyle(Color.cream)
        .padding(26)
        .background(Color.ink.opacity(0.97), in: RoundedRectangle(cornerRadius: 18))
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
                    GameView(session: HubSession(hub: Fixtures.hub, state: state)) {}
                }
            }
            .tabItem { Text(name) }
        }
    }
}
#endif
