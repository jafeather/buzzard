import BuzzardKit
import SwiftUI

/// Setup: the same sections as the web settings page, and diagnostics. A list with the section
/// beside it on an iPad; one after the other on an iPhone.
struct SettingsView: View {
    enum Page: String, CaseIterable, Identifiable {
        case game, ages, sound, look, phones, ai, wifi, diagnostics, feedback, hub
        var id: Self { self }               // the list selects by id, so it must be the page itself

        var title: String {
            switch self {
            case .game: "Game"
            case .ages: "Players' ages"
            case .sound: "Sound and voice"
            case .look: "Theme and birthdays"
            case .phones: "Who can host"
            case .ai: "AI assistants"
            case .wifi: "Wi-Fi"
            case .diagnostics: "Diagnostics"
            case .feedback: "Feedback"
            case .hub: "This hub"
            }
        }

        var icon: String {
            switch self {
            case .game: "timer"
            case .ages: "person.2.fill"
            case .sound: "speaker.wave.2.fill"
            case .look: "paintpalette.fill"
            case .phones: "lock.iphone"
            case .ai: "sparkles"
            case .wifi: "wifi"
            case .diagnostics: "stethoscope"
            case .feedback: "bubble.left.fill"
            case .hub: "tv.badge.wifi"
            }
        }
    }

    let state: HostState
    let leave: () -> Void
    @State private var page: Page?
    @State private var columns = NavigationSplitViewVisibility.all      // the list stays, also on an upright iPad
    @Environment(\.horizontalSizeClass) private var width
    @Environment(\.colors) private var t

    var body: some View {
        // Not a split view on an iPhone: folded into one column, it shows the page but never starts
        // the page's .task, so nothing is loaded from the hub.
        if width == .regular { split } else { stack }
    }

    private var split: some View {
        NavigationSplitView(columnVisibility: $columns) {
            List(Page.allCases, selection: $page) { p in
                row(p).tag(p).listRowBackground(p == page ? t.wing : t.plum)
            }
            .themedForm(t)
            .navigationTitle("Settings")
        } detail: {
            // Its own stack, for the pages that open another one (a picker, the ring's colors).
            NavigationStack { screen(page ?? .game) }.id(page)
        }
        .navigationSplitViewStyle(.balanced)
        .themedBars(t)
        .onAppear { if page == nil { page = .game } }       // something is always open
    }

    private var stack: some View {
        NavigationStack {
            List(Page.allCases) { p in
                NavigationLink(value: p) { row(p) }.listRowBackground(t.plum)
            }
            .themedForm(t)
            .navigationTitle("Settings")
            .navigationDestination(for: Page.self) { screen($0) }
        }
        .themedBars(t)
    }

    private func row(_ p: Page) -> some View {
        Label(p.title, systemImage: p.icon).accessibilityIdentifier("settings-\(p.rawValue)")
    }

    private func screen(_ p: Page) -> some View {
        Group {
            switch p {
            case .game: GameSettings(state: state)
            case .ages: AgeSettings()
            case .sound: SoundSettings(state: state)
            case .look: LookSettings(state: state)
            case .phones: PhoneSettings(state: state)
            case .ai: AISettings(state: state)
            case .wifi: WifiSettings(state: state)
            case .diagnostics: DiagnosticsView()
            case .feedback: FeedbackView(state: state)
            case .hub: HubSettings(state: state, leave: leave)
            }
        }
        .themedForm(t)
        .navigationTitle(p.title).navigationBarTitleDisplayMode(.inline)
    }
}

// MARK: game

private struct GameSettings: View {
    let state: HostState
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        let g = state.game, s = g.settings
        Form {
            Section {
                HubSlider(title: "Time to buzz in", value: Int(s.buzzTimeoutS), range: 0...15, step: 1, label: seconds) {
                    await session.send(.settings("buzz_timeout_s", .int($0)))
                }
                HubToggle(title: "Open buzzing by itself when clues aren't read aloud", value: s.openAfterReading) {
                    await session.send(.settings("open_after_reading", .bool($0)))
                }
            } footer: {
                Note("When a clue is read aloud, buzzing always opens by itself once the reading ends. With this on, clues that aren't read aloud open too, after a time worked out from their length. You can still open early; Stop reading leaves it to you.")
            }
            .listRowBackground(t.plum)
            Section {
                HubSlider(title: "Quiz ladder: time to answer", value: s.questionTimerS, range: 0...120, step: 15, label: seconds) {
                    await session.send(.settings("question_timer_s", .int($0)))
                }
            } footer: {
                Note("Running out is like walking away. It stops during lifelines. Starts with the next question.")
            }
            .listRowBackground(t.plum)
            if let f = s.finalTimerS {
                Section {
                    HubSlider(title: "Final round: time to answer", value: f, range: 0...120, step: 5, label: { $0 == 0 ? "no timer" : "\($0) s" }) {
                        await session.send(.settings("final_timer_s", .int($0)))
                    }
                } footer: {
                    Note("Seconds to write the final answer down. It starts by itself when the TV has read the clue aloud, else with the host button or Start the timer.")
                }
                .listRowBackground(t.plum)
            }
            Section {
                ForEach(g.players) { p in
                    HubSlider(title: p.name, value: p.handicapMs, range: 0...300, step: 25, label: { $0 == 0 ? "off" : "\($0) ms" }) {
                        await session.send(.handicap(p.id, $0))
                    }
                    .tint(Color(hex: p.color))
                }
            } header: { Text("Handicap") } footer: { Note("Slows a buzzer, so younger players get a chance.") }
            .listRowBackground(t.plum)
            if let c = g.catchUp { catchUp(c, g) }
        }
    }

    private func seconds(_ s: Int) -> String { s == 0 ? "no limit" : "\(s) s" }

    private func catchUp(_ c: CatchUp, _ g: GameState) -> some View {
        Section {
            HubToggle(title: "Catch-up (automatic)", value: c.on) { await session.send(.catchUp("on", .bool($0))) }
            if c.on {
                HubSlider(title: "Starts at a lead of", value: c.threshold, range: 0...10000, step: 500, label: Money.format) {
                    await session.send(.catchUp("threshold", .int($0)))
                }
                HubSlider(title: "Per $1,000 more", value: c.stepMs, range: 25...300, step: 25, label: { "\($0) ms" }) {
                    await session.send(.catchUp("step_ms", .int($0)))
                }
                HubSlider(title: "At most", value: c.capMs, range: 50...500, step: 50, label: { "\($0) ms" }) {
                    await session.send(.catchUp("cap_ms", .int($0)))
                }
                let slowed = g.players.filter { $0.catchUpMs > 0 }
                Note("Right now: " + (slowed.isEmpty ? "nobody is slowed down."
                    : slowed.map { "🐢 \($0.name) +\($0.catchUpMs) ms" + ($0.handicapMs > 0 ? " (\($0.handicapMs + $0.catchUpMs) ms with the handicap above)" : "") }
                        .joined(separator: ", ") + ".") + " Changes during a clue count from the next one.")
            }
        } footer: {
            Note("A player far ahead of second place gets a short buzzer delay, shown on the TV. It grows with the lead and goes away as the gap closes. Saved with this game.")
        }
        .listRowBackground(t.plum)
    }
}

// MARK: players' ages

private struct AgeSettings: View {
    @State private var ages: [String: PlayerAge]?
    @State private var name = ""
    @State private var age = PlayerAge.years(8)
    @State private var problem: String?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        Form {
            Section {
                ForEach((ages ?? [:]).sorted { $0.key.localizedCaseInsensitiveCompare($1.key) == .orderedAscending }, id: \.key) { who, age in
                    HStack {
                        Text(who)
                        Spacer()
                        Text(age.text).foregroundStyle(t.soft)
                        Button("Remove", systemImage: "trash") { save(who, nil) }
                            .labelStyle(.iconOnly).buttonStyle(.text(t.coral))
                            .accessibilityLabel("Forget \(who)'s age")
                    }
                }
                if ages?.isEmpty == true { Note("No ages saved yet.") }
                if ages == nil, problem == nil { ProgressView() }
                if let problem { Note(problem, bad: true) }
            }
            .listRowBackground(t.plum)
            Section {
                TextField("Name", text: $name).textInputAutocapitalization(.words).autocorrectionDisabled()
                Picker("Age", selection: $age) { ForEach(PlayerAge.choices, id: \.self) { Text($0.text).tag($0) } }
                Button("Save") {
                    let who = String(name.trimmingCharacters(in: .whitespaces).prefix(24))
                    hideKeyboard()
                    save(who, age)
                }
                .buttonStyle(.textRow)
                .disabled(name.trimmingCharacters(in: .whitespaces).isEmpty)
            } footer: {
                Note("So a new game can be pitched to everyone without asking each time. Saved on this hub; your connected AI assistants can read them when they plan a game. A year is added each year.")
            }
            .listRowBackground(t.plum)
        }
        .task { await load() }
    }

    private func load() async {
        do { ages = try await session.api.ages(); problem = nil }
        catch is CancellationError {}
        catch { problem = error.localizedDescription }
    }

    private func save(_ who: String, _ age: PlayerAge?) {
        Task {
            guard await session.send(.age(who, age)) else { return }
            if age != nil { name = "" }
            await load()
        }
    }
}

// MARK: sound and voice

private struct SoundSettings: View {
    let state: HostState
    @State private var voices: [Voice] = []
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        let s = state.game.settings, a = state.audio
        Form {
            Section {
                HubToggle(title: "TV sound", value: s.soundOn) { await session.send(.settings("sound_on", .bool($0))) }
                HubSlider(title: "Volume", value: s.volume, range: 0...100, step: 5, label: { "\($0)%" }) {
                    await session.send(.settings("volume", .int($0)))
                }
                .disabled(!s.soundOn)
            } footer: { Note("The TV plays a chime when you change the volume.") }
            .listRowBackground(t.plum)
            if a.available {
                Section {
                    let shown = a.choice ?? a.voice ?? ""
                    HubValue(value: shown, send: { await session.send(.settings("voice", .string($0))) }) { pick in
                        Picker("Voice", selection: pick) {
                            if !voices.contains(where: { $0.id == pick.wrappedValue }) {
                                Text(a.voiceName ?? "Installed voice").tag(pick.wrappedValue)
                            }
                            ForEach(voices) { Text($0.label).tag($0.id) }
                        }
                        .pickerStyle(.navigationLink)
                    }
                    if a.voiceError != nil, let choice = a.choice {
                        Button("Try again") { session.act(.settings("voice", .string(choice))) }.buttonStyle(.textRow)
                    }
                    HubValue(value: s.voiceSpeed, send: { await session.send(.settings("voice_speed", .string($0))) }) { pick in
                        Picker("Voice speed", selection: pick) {
                            Text("Normal").tag("normal")
                            Text("Slower").tag("slower")
                        }
                    }
                    Link("Hear samples", destination: URL(string: "https://rhasspy.github.io/piper-samples/")!).buttonStyle(.textRow)
                } header: { Text("Reading clues aloud") } footer: { Note(a.voiceNote, bad: a.voiceError != nil) }
                .listRowBackground(t.plum)
            }
        }
        // Again when the voice changes: it's on the hub now, so no more "download".
        .task(id: a.voice) { if let v = try? await session.api.voices() { voices = v } }
    }
}

// MARK: theme and birthdays

private struct LookSettings: View {
    let state: HostState
    @State private var themes: [ThemeInfo] = []
    @State private var name = ""
    @State private var month = 1
    @State private var day = 1
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        let choice = state.game.settings.theme
        Form {
            Section {
                HubValue(value: choice, send: { await session.send(.settings("theme", .string($0))) }) { pick in
                    Picker("Theme", selection: pick) {
                        Text("Automatic (by date)").tag("auto")
                        ForEach(themes) { Text(label($0)).tag($0.id) }
                        if pick.wrappedValue != "auto", !themes.contains(where: { $0.id == pick.wrappedValue }) {
                            Text(state.hub.theme?.label ?? pick.wrappedValue).tag(pick.wrappedValue)
                        }
                    }
                    .pickerStyle(.navigationLink)
                }
            } footer: {
                if let now = state.hub.theme?.label { Note("Showing now: \(now)" + (choice == "auto" ? " (picked by today's date)" : "")) }
            }
            .listRowBackground(t.plum)
            Section {
                ForEach(state.birthdays) { b in
                    HStack {
                        Text(b.name)
                        Spacer()
                        Text("\(Self.monthName(b.month)) \(b.day)").foregroundStyle(t.soft)
                        Button("Remove", systemImage: "trash") { session.act(.birthday(b.name, "")) }
                            .labelStyle(.iconOnly).buttonStyle(.text(t.coral))
                            .accessibilityLabel("Remove \(b.name)'s birthday")
                    }
                }
                TextField("Name", text: $name).textInputAutocapitalization(.words).autocorrectionDisabled()
                HStack {
                    Picker("Month", selection: $month) { ForEach(1...12, id: \.self) { Text(Self.monthName($0)).tag($0) } }
                    Picker("Day", selection: $day) { ForEach(1...31, id: \.self) { Text("\($0)").tag($0) } }
                }
                .pickerStyle(.menu).labelsHidden()
                Button("Add birthday", action: add).buttonStyle(.textRow).disabled(name.trimmingCharacters(in: .whitespaces).isEmpty)
            } header: { Text("Birthdays") } footer: {
                Note("On the day, the birthday theme shows by itself with \"Happy Birthday\" and the name on the TV, unless you picked a theme above. Only the month and day are saved, on this hub.")
            }
            .listRowBackground(t.plum)
        }
        .task { if let l = try? await session.api.themes() { themes = l } }
    }

    private func add() {
        let who = String(name.trimmingCharacters(in: .whitespaces).prefix(24)), date = String(format: "%02d-%02d", month, day)
        hideKeyboard()
        Task { if await session.send(.birthday(who, date)) { name = "" } }
    }

    private static func monthName(_ m: Int) -> String { Calendar.current.shortMonthSymbols[max(0, min(11, m - 1))] }

    /// "Christmas · Dec 1–Dec 26"
    private func label(_ x: ThemeInfo) -> String {
        let day = { (md: String) in "\(Self.monthName(Int(md.prefix(2)) ?? 1)) \(Int(md.suffix(2)) ?? 1)" }
        let dates = x.dates.map { "\(day($0.from))–\(day($0.to))" }.joined(separator: ", ")
        return dates.isEmpty ? x.label : "\(x.label) · \(dates)"
    }
}

// MARK: AI assistants

private struct AISettings: View {
    let state: HostState
    @State private var agents: [Agent]?
    @State private var cloud: CloudOverview?
    @State private var code: LinkCode?
    @State private var problem: String?
    @State private var copied = false
    @State private var ask: Ask?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        let connect = session.hub.url.appendingPathComponent("connect")
        Form {
            if let m = state.maker {
                Section {
                    NavigationLink { AIAccountView(state: state, inSettings: true) } label: {
                        LabeledContent("Make games with your own AI", value: !m.connected ? "Off" : m.ai.isEmpty ? "On" : m.ai)
                    }
                }
                .listRowBackground(t.plum)
            }
            Section {
                ForEach(agents ?? []) { a in
                    assistant(a.name, nil, a.lastUsed) {
                        ask = Ask(title: "Disconnect \"\(a.name)\"?", message: "Its key stops working right away.",
                                  button: "Disconnect", destructive: true) { remove { try await $0.removeAgent(a.id) } }
                    }
                }
                if agents?.isEmpty == true { Note("No AI assistants connected yet.") }
                Link("Open the Connect page", destination: connect).buttonStyle(.textRow)
            } header: { Text("On this network") } footer: {
                Note("To pair Claude, Copilot, Cursor and others, open \(connect.absoluteString) on the computer the assistant runs on, and enter the code from the TV.")
            }
            .listRowBackground(t.plum)
            if let c = state.cloud, c.configured { cloudSections(c) }
            if let problem { Section { Note(problem, bad: true) }.listRowBackground(t.plum) }
        }
        .confirms($ask)
        .task(id: state.cloud?.connected) { await load() }
        .refreshable { await load() }
    }

    @ViewBuilder private func cloudSections(_ c: CloudStatus) -> some View {
        let s = state.game.settings
        Section {
            ForEach(cloud?.links ?? []) { l in
                assistant(l.name ?? "Assistant", l.otherHubs.flatMap { $0.isEmpty ? nil : "also " + $0.joined(separator: ", ") }, l.lastUsed) {
                    ask = Ask(title: "Unlink \"\(l.name ?? "Assistant")\"?", message: "It stops working right away.",
                              button: "Unlink", destructive: true) { remove { try await $0.removeCloudLink(l.id) } }
                }
            }
            if cloud?.links?.isEmpty == true { Note("No cloud assistants linked yet.") }
            Button("Link an assistant (get a code)", action: getCode).buttonStyle(.textRow)
            if let code { codeRow(code) }
            if let url = c.mcpURL {
                Button {
                    UIPasteboard.general.string = url
                    copied = true
                } label: {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(copied ? "Copied" : "Copy the connector address")
                        Note(url)
                    }
                }
                .buttonStyle(.textRow)
            }
            if let e = cloud?.error { Note(e, bad: true) }
        } header: {
            Text("Cloud AI (\(c.connected ? "connected" : "offline: \(c.error ?? "connecting…")"))")
        } footer: {
            Note("In the AI app, add a custom connector with this address, then enter a code from here when it asks. The Connect page above goes through it step by step.")
        }
        .listRowBackground(t.plum)
        Section {
            HubNameField(name: s.hubName)
        } header: { Text("This hub's name") } footer: {
            Note("Linking one assistant to several Buzzards? Get a code on each hub and type them all on the sign-in page; the assistant then switches between hubs by name.")
        }
        .listRowBackground(t.plum)
        Section {
            HubToggle(title: "Allow cloud assistants", value: s.cloudOn) { await session.send(.settings("cloud_on", .bool($0))) }
            HubToggle(title: "They can also run a game", note: "Off: they can only write, save and list games. Wi-Fi and settings never work from the cloud.",
                      value: s.cloudCanHost) { await session.send(.settings("cloud_can_host", .bool($0))) }
            HubToggle(title: "Share health stats", note: "Lets the owner's dashboard see that this hub is up, its version, whether the buttons and lights work, how many games are played, and how long making read-aloud audio takes. Never questions, names, pictures or scores.",
                      value: s.statsOn) { await session.send(.settings("stats_on", .bool($0))) }
        }
        .listRowBackground(t.plum)
    }

    private func codeRow(_ code: LinkCode) -> some View {
        TimelineView(.periodic(from: .now, by: 1)) { now in
            let left = max(0, Int(code.expiresAt.timeIntervalSince(now.date)))
            VStack(spacing: 4) {
                Text(code.code).font(.lilita(34)).kerning(4).foregroundStyle(t.gold).opacity(left > 0 ? 1 : 0.3).textSelection(.enabled)
                Note(left > 0 ? "Type this in your AI app's sign-in page. Works once, \(left / 60):\(String(format: "%02d", left % 60)) left."
                    : "Expired: get a new code.")
            }
            .frame(maxWidth: .infinity)
        }
    }

    private func assistant(_ name: String, _ more: String?, _ used: Double?, remove: @escaping () -> Void) -> some View {
        HStack {
            VStack(alignment: .leading) {
                Text(name).font(.nunito(16, bold: true))
                Note([more, Self.ago(used)].compactMap { $0 }.joined(separator: " · "))
            }
            Spacer()
            Button("Remove", action: remove).buttonStyle(.text(t.coral))
        }
    }

    private static func ago(_ time: Double?) -> String {
        guard let time else { return "never used" }
        return "used " + Date(timeIntervalSince1970: time).formatted(.relative(presentation: .named))
    }

    private func load() async {
        do {
            agents = try await session.api.agents()
            if state.cloud?.configured == true { cloud = try await session.api.cloud() }
            problem = nil
        } catch is CancellationError {
        } catch { problem = error.localizedDescription }
    }

    private func getCode() {
        Task {
            do { code = try await session.api.linkCode(); problem = nil }
            catch { problem = error.localizedDescription }
        }
    }

    private func remove(_ call: @escaping @Sendable (HubAPI) async throws -> Void) {
        Task { await session.run(quiet: false, call); await load() }
    }
}

private struct HubNameField: View {
    let name: String
    @State private var text = ""
    @FocusState private var focused: Bool
    @Environment(HostSession.self) private var session

    var body: some View {
        TextField("e.g. Home, Grandma's", text: $text)
            .focused($focused).submitLabel(.done)
            .onAppear { text = name }
            .onChange(of: name) { _, new in if !focused { text = new } }
            .onChange(of: focused) { _, now in
                guard !now, text != name else { return }
                Task { if !(await session.send(.settings("hub_name", .string(String(text.prefix(40)))))) { text = name } }
            }
    }
}

// MARK: Wi-Fi

private struct WifiSettings: View {
    let state: HostState
    @State private var wifi: WifiOverview?
    @State private var nearby: (list: [WifiOverview.Nearby], error: String?)?
    @State private var scanning = false
    @State private var saving = false
    @State private var ssid = ""
    @State private var password = ""
    @State private var showing = false
    @State private var problem: String?
    @State private var ask: Ask?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        Form {
            Section {
                if let w = wifi {
                    Text(w.now).font(.nunito(17, bold: true))
                    if w.backend == "simulator" { Note("Simulator: these are pretend networks.") }
                    if let job = state.wifiJob ?? w.job {
                        Text(job.text(hotspot: w.hotspot)).foregroundStyle(job.state == "failed" ? t.coral : t.zap)
                    }
                    ForEach(w.saved) { n in
                        HStack {
                            Text(n.ssid)
                            if n.active { Tag(text: "in use") }
                            Spacer()
                            Button("Forget") {
                                ask = Ask(title: "Forget \(n.ssid)?", message: "The hub won't join it again.", button: "Forget", destructive: true) {
                                    Task { problem = await session.run(quiet: true) { try await $0.forgetWifi(n.ssid) }; await load() }
                                }
                            }
                            .buttonStyle(.text(t.coral)).disabled(!w.canForget(n))
                        }
                    }
                    if w.saved.isEmpty { Note("No saved networks.") }
                } else if problem == nil { ProgressView() }
            } header: { Text("The hub's networks") }
            .listRowBackground(t.plum)
            Section {
                TextField("Network name", text: $ssid).textInputAutocapitalization(.never).autocorrectionDisabled()
                HStack {
                    Group {
                        if showing { TextField("Password (empty if open)", text: $password) }
                        else { SecureField("Password (empty if open)", text: $password) }
                    }
                    .textInputAutocapitalization(.never).autocorrectionDisabled()
                    .submitLabel(.join).onSubmit { if !ssid.trimmingCharacters(in: .whitespaces).isEmpty { join() } }
                    Button(showing ? "Hide" : "Show") { showing.toggle() }.buttonStyle(.text())
                }
                .alignmentGuide(.listRowSeparatorLeading) { _ in 0 }      // not only under "Show"
                Group {
                    Button("Save and join") { join() }
                    Button("Save for later") { add(join: false) }
                }
                .buttonStyle(.textRow).disabled(ssid.trimmingCharacters(in: .whitespaces).isEmpty)
                if let problem { Note(problem, bad: true) }
            } header: { Text("Add a network") } footer: { Note("It's tried after the ones above.") }
            .disabled(saving)
            .listRowBackground(t.plum)
            Section {
                Button { Task { await scan() } } label: {
                    HStack { Text(scanning ? "Looking…" : "Find networks nearby"); Spacer(); if scanning { ProgressView() } }
                }
                .buttonStyle(.textRow)
                .disabled(scanning)
                if let nearby {
                    if let e = nearby.error { Note(e, bad: true) }
                    ForEach(nearby.list) { n in
                        HStack {
                            Text(n.ssid)
                            if n.secure { Image(systemName: "lock.fill").font(.caption).foregroundStyle(t.muted).accessibilityLabel("Needs a password") }
                            Spacer()
                            if let s = n.signal { Text("\(s)%").foregroundStyle(t.soft).monospacedDigit() }
                            if wifi?.saved.contains(where: { $0.ssid == n.ssid }) == true { Note("saved") }
                            else { Button("Use") { ssid = n.ssid; password = "" }.buttonStyle(.text()) }
                        }
                    }
                    if nearby.list.isEmpty {
                        Note(wifi?.hotspot == true ? "Can't look while the hotspot is on: type the network's name." : "Nothing found.")
                    }
                }
            }
            .listRowBackground(t.plum)
        }
        .confirms($ask)
        .task(id: state.wifiJob) { await load() }
    }

    private func load() async {
        do { wifi = try await session.api.wifi() }
        catch is CancellationError {}
        catch { if wifi == nil { problem = error.localizedDescription } }       // else: the network is changing
    }

    private func scan() async {
        scanning = true
        do {
            let w = try await session.api.wifi(scan: true)
            wifi = w
            nearby = (w.nearby ?? [], w.scanError)
        } catch { problem = error.localizedDescription }
        scanning = false
    }

    private func join() {
        guard wifi?.hotspot == true else { return add(join: true) }
        ask = Ask(title: "Join \(ssid)?",
                  message: "This device is on the hub's hotspot, which turns off when the hub joins \(ssid). Connect this device to \(ssid) too, then open Buzzard again. If the hub can't join, the hotspot comes back.",
                  button: "Join") { add(join: true) }
    }

    private func add(join: Bool) {
        let name = ssid.trimmingCharacters(in: .whitespaces), pw = password
        guard !name.isEmpty else { problem = "Type or pick a network name."; return }
        saving = true
        Task {
            problem = await session.run(quiet: true) { try await $0.addWifi(name, password: pw, join: join) }
            saving = false
            if problem == nil { ssid = ""; password = ""; await load() }
        }
    }
}

// MARK: feedback, and the hub itself

private struct FeedbackView: View {
    let state: HostState
    @State private var kind = "bug"
    @State private var message = ""
    @State private var result: String?
    @State private var sending = false
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        Form {
            Section {
                Picker("About", selection: $kind) {
                    Text("Something's broken").tag("bug")
                    Text("An idea").tag("idea")
                    Text("A question").tag("question")
                    Text("Something we loved").tag("praise")
                }
                TextField("What happened, or what you'd like…", text: $message, axis: .vertical).lineLimit(5...12)
                Button("Send", action: send).buttonStyle(.textRow).disabled(sending || message.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                if let result { Text(result) }
            } footer: { Note("It goes to the Buzzard developer. Your AI assistant can send these too: \"tell the Buzzard developer…\".") }
            .listRowBackground(t.plum)
        }
    }

    private func send() {
        sending = true
        let text = String(message.prefix(2000)), game = state.game.id
        Task {
            do {
                result = try await session.api.feedback(kind: kind, message: text, game: game.isEmpty ? nil : game).text
                message = ""
            } catch { result = "Couldn't send: \(error.localizedDescription)" }
            sending = false
        }
    }
}

private struct HubSettings: View {
    let state: HostState
    let leave: () -> Void
    @State private var ask: Ask?
    @State private var working = false
    @State private var result: (text: String, bad: Bool)?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t
    @Environment(\.changeMode) private var changeMode

    var body: some View {
        Form {
            Section {
                LabeledContent("Hub", value: session.hub.name)
                LabeledContent("Address", value: session.hub.url.absoluteString)
                if let ip = state.hub.network?.ip { LabeledContent("IP address", value: ip) }
                LabeledContent("Connection", value: session.connected ? "Connected" : "Reconnecting…")
            }
            .listRowBackground(t.plum)
            Section {
                Button("Choose another hub", action: leave).buttonStyle(.textRow)
                Button(PlayMode.alone.title) { changeMode(.alone) }.buttonStyle(.textRow)
            } footer: { Note("A game on this hub keeps going. \(PlayMode.alone.title) needs no hub: \(PlayMode.alone.about)") }
            .listRowBackground(t.plum)
            Section {
                Group {
                    Button("Restart the hub") { confirm(.restart) }
                    Button("Shut down the hub") { confirm(.shutdown) }
                }
                .buttonStyle(.textRow).disabled(working || !session.connected)
                if let result { Note(result.text, bad: result.bad) }
            } footer: { Note("To turn it on again after a shutdown, press the hub's power button, or unplug the power and plug it back in.") }
            .listRowBackground(t.plum)
        }
        .confirms($ask)
        // Back after a restart: what the hub said before no longer holds.
        .onChange(of: state.hub.boot) { result = nil }
    }

    private func confirm(_ what: HubAPI.Power) {
        let off = what == .shutdown, playing = HostScreen(state.game).playing
        ask = Ask(title: off ? "Shut down the hub?" : "Restart the hub?",
                  message: (off ? "Someone has to turn it on again at the hub itself." : "It takes about a minute.")
                      + (playing ? " The game being played stops; you can resume it on the Play tab afterwards." : ""),
                  button: off ? "Shut down" : "Restart", destructive: off || playing) { run(what, duringGame: playing) }
    }

    private func run(_ what: HubAPI.Power, duringGame: Bool) {
        working = true
        Task {
            do { result = (try await session.api.power(what, duringGame: duringGame), false) }
            catch { result = (error.localizedDescription, true) }
            working = false
        }
    }
}
