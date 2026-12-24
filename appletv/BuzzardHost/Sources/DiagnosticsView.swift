import BuzzardKit
import SwiftUI

/// The web /diag page: are the buttons, the light ring, the card reader and the hub itself well?
struct DiagnosticsView: View {
    @State private var d: Diagnostics?
    @State private var problem: String?
    @State private var storage: StorageUse?
    @State private var cal: RingCalibration?
    @State private var ask: Ask?
    @State private var naming: String?          // the card being named
    @State private var cardName = ""
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        Form {
            if let problem { Section { Note(problem, bad: true) }.listRowBackground(t.plum) }
            if let d {
                Section("Buttons") { buttons(d) }.listRowBackground(t.plum)
                Section("Light ring") { ring(d) }.listRowBackground(t.plum)
                if cal != nil {
                    Section {
                        NavigationLink("Ring colors") { RingColorsView(cal: $cal) }
                    }
                    .listRowBackground(t.plum)
                }
                if let n = d.nfc { cards(n, simulator: d.simulator) }
                if let s = storage { storageSections(s) }
                Section("Hub") {
                    ForEach(d.facts) { f in
                        LabeledContent(f.id) { Text(f.text).foregroundStyle(f.warn ? t.coral : t.soft).multilineTextAlignment(.trailing) }
                    }
                }
                .listRowBackground(t.plum)
            } else if problem == nil {
                ProgressView().listRowBackground(t.plum)
            }
        }
        .confirms($ask)
        .alert("Name this card", isPresented: Binding(get: { naming != nil }, set: { if !$0 { naming = nil } }), presenting: naming) { id in
            TextField("Name", text: $cardName)
            Button("Save") { let name = cardName; call { try await $0.nameCard(id, name) } }
            Button("Cancel", role: .cancel) {}
        }
        .task {                                                 // twice a second, so a press shows at once
            while !Task.isCancelled {
                do { d = try await session.api.diagnostics(); problem = nil }
                catch is CancellationError {}                   // the loop ends if the page went away; else ask again
                catch { problem = error.localizedDescription }
                try? await Task.sleep(for: .milliseconds(500))
            }
        }
        .task {
            cal = try? await session.api.calibration()
            while !Task.isCancelled {
                await measure()
                try? await Task.sleep(for: .seconds(30))
            }
        }
    }

    private func measure() async { if let s = try? await session.api.storage() { storage = s } }

    private func call(_ c: @escaping @Sendable (HubAPI) async throws -> Void) { Task { await session.run(c) } }

    // MARK: buttons and ring

    private static let pads = [("H", "Host", "#f3e9d2"), ("R", "Red", "#e53935"), ("G", "Green", "#43a047"),
                               ("B", "Blue", "#1e88e5"), ("Y", "Yellow", "#fdd835")]

    @ViewBuilder private func buttons(_ d: Diagnostics) -> some View {
        if let e = d.buttons?.error { Note(e, bad: true) }
        HStack(spacing: 10) {
            ForEach(Self.pads, id: \.0) { id, name, color in
                let lit = d.isLit(id)
                Button { if d.simulator { call { try await $0.press(id) } } } label: {
                    VStack(spacing: 4) {
                        Circle().fill(Color(hex: color)).overlay(Circle().strokeBorder(lit ? Color.white : .ink, lineWidth: 3))
                            .aspectRatio(1, contentMode: .fit).frame(maxWidth: 64).opacity(lit ? 1 : 0.35)
                        Text(name).font(.nunito(12, bold: true)).lineLimit(1).minimumScaleFactor(0.7)
                    }
                    .frame(maxWidth: .infinity)
                }
                .buttonStyle(.plain)
                .allowsHitTesting(d.simulator)
                .accessibilityLabel("\(name) button\(lit ? ", pressed" : "")")
            }
        }
        Note(d.simulator ? "Simulator: tap a button to press it." : "Each one lights while it's held down. Press each remote and check that the right one lights.")
        if !d.presses.isEmpty {
            DisclosureGroup("Recent presses") {
                ForEach(d.presses.prefix(15).indices, id: \.self) { i in
                    let p = d.presses[i]
                    HStack {
                        Dot(color: Self.pads.first { $0.0 == p.button }?.2 ?? "#888888")
                        VStack(alignment: .leading) {
                            Text(p.result ?? "").font(.nunito(14, bold: true))
                            Note("\(p.phase ?? "") · lag \(String(format: "%.1f", p.lagMs ?? 0)) ms · \(p.source ?? "")")
                        }
                        Spacer()
                        Text("\(Diagnostics.ago(p.agoS)) ago").font(.nunito(13)).foregroundStyle(t.soft).monospacedDigit()
                    }
                }
                Note("Lag is the time from the press to the app handling it. The press time itself decides who was first, so lag doesn't change who wins.")
            }
        }
    }

    @ViewBuilder private func ring(_ d: Diagnostics) -> some View {
        if let e = d.ring?.error { Note(e, bad: true) }
        HStack {
            Spacer()
            RingPicture(pixels: d.ring?.pixels ?? []).frame(width: 150, height: 150)
            Spacer()
        }
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 92), spacing: 8)], spacing: 10) {
            ForEach(["red", "green", "blue", "yellow", "white", "rainbow", "chase", "off", "auto"], id: \.self) { p in
                Button(p == "auto" ? "Game" : p.capitalized) { call { try await $0.testRing(p) } }
                    .buttonStyle(.chunky(p == "auto" ? .gold : .plain, small: true))
                    .accessibilityLabel(p == "auto" ? "Back to the game's lights" : "Test \(p)")
            }
        }
        Note("Driver: \(d.ring?.driver ?? "none")"
            + (d.ring?.brightness.map { " · brightness cap \(Int(($0 * 100).rounded()))%" } ?? "")
            + (d.ring?.testPattern.map { " · testing \"\($0)\"" } ?? " · following the game"))
    }

    // MARK: cards

    @ViewBuilder private func cards(_ n: Diagnostics.Cards, simulator: Bool) -> some View {
        Section("NFC cards") {
            if let e = n.reader.error { Note(e, bad: true) }
            Note(n.note)
            if simulator { Button("Tap a test card") { call { try await $0.tapCard("04:A2:2B:C1:5D:6E:80") } }.buttonStyle(.textRow) }
            ForEach(n.taps.prefix(5).indices, id: \.self) { i in
                let tap = n.taps[i]
                HStack {
                    VStack(alignment: .leading) {
                        Text(n.name(tap.card) ?? tap.card).font(.nunito(15, bold: true))
                        Note("\(tap.result ?? "") · \(Diagnostics.ago(tap.agoS)) ago")
                    }
                    Spacer()
                    if n.name(tap.card) == nil { Button("Name it") { rename(tap.card, "") }.buttonStyle(.text()) }
                }
            }
            if !n.cards.isEmpty {
                DisclosureGroup("Saved cards (\(n.cards.count))") {
                    ForEach(n.cards) { c in
                        HStack {
                            VStack(alignment: .leading) { Text(c.name); Note(c.id) }
                            Spacer()
                            Button("Rename") { rename(c.id, c.name) }.buttonStyle(.text())
                            Button("Forget") {
                                ask = Ask(title: "Forget \"\(c.name)\"?", button: "Forget", destructive: true) { call { try await $0.forgetCard(c.id) } }
                            }
                            .buttonStyle(.text(t.coral))
                        }
                    }
                }
            }
        }
        .listRowBackground(t.plum)
    }

    private func rename(_ id: String, _ name: String) { cardName = name; naming = id }

    // MARK: storage

    @ViewBuilder private func storageSections(_ s: StorageUse) -> some View {
        let size = StorageUse.size
        let parts = [("System data", "#1fa08c", s.system.bytes, "Raspberry Pi OS, the Buzzard app, logs"),
                     ("Voice data", "#e0674f", s.voice.bytes, "game audio \(size(s.voice.audio)) · voices \(size(s.voice.voices))"),
                     ("Game data", "#8f6fe8", s.game.bytes, "games, players, scores, pictures \(size(s.game.library)) · backups \(size(s.game.backups))")]
        Section("Storage") {
            Text("\(size(s.used)) used of \(size(s.total)) · \(size(s.free)) free").font(.nunito(16, bold: true))
            GeometryReader { geo in
                HStack(spacing: 2) {
                    ForEach(parts, id: \.0) { p in
                        if p.2 > 0 {
                            Color(hex: p.1).frame(width: max(4, (geo.size.width - 8) * CGFloat(p.2) / CGFloat(max(1, s.total))))
                        }
                    }
                    Spacer(minLength: 0)
                }
                .background(t.night)
            }
            .frame(height: 12).clipShape(Capsule()).accessibilityHidden(true)
            ForEach(parts, id: \.0) { p in
                HStack {
                    RoundedRectangle(cornerRadius: 3).fill(Color(hex: p.1)).frame(width: 12, height: 12)
                    VStack(alignment: .leading) { Text(p.0); Note(p.3) }
                    Spacer()
                    Text(size(p.2)).monospacedDigit()
                }
            }
        }
        .listRowBackground(t.plum)
        Section {
            DisclosureGroup("Voice audio by game") {
                ForEach(s.games) { g in audioRow(g, s) }
                if s.voice.unused > 0 {
                    LabeledContent("Old audio no game uses", value: size(s.voice.unused))
                }
            }
            if s.readAloudAvailable, s.voice.audio > 0 {
                Button("Clear all voice audio") {
                    ask = Ask(title: "Clear the voice audio of every game?", message: "The game on the TV keeps its audio unless it's over.",
                              button: "Clear", destructive: true) { clear(.clearAllAudio) }
                }
                .buttonStyle(TextButton(color: t.coral, row: true))
            }
        } footer: {
            Note("Clearing deletes only a game's voice audio; the game stays. The audio is made again when you next play the game. That takes a few minutes, and clues play silently until it's ready.")
        }
        .listRowBackground(t.plum)
    }

    private func audioRow(_ g: StorageUse.GameAudio, _ s: StorageUse) -> some View {
        let notes = [g.inPlay ? "being played now" : nil,
                     g.lastPlayed.map { "last played " + Date(timeIntervalSince1970: $0).formatted(date: .abbreviated, time: .omitted) },
                     g.archived ? "archived" : nil].compactMap { $0 }
        return HStack {
            VStack(alignment: .leading) {
                Text(g.title)
                if !notes.isEmpty { Note(notes.joined(separator: " · ")) }
            }
            Spacer()
            Text(g.cleared ? "cleared" : g.bytes > 0 ? StorageUse.size(g.bytes) : "none yet").foregroundStyle(t.soft).monospacedDigit()
            if !g.cleared, g.bytes > 0, s.readAloudAvailable {
                Button("Clear") {
                    ask = Ask(title: "Clear the voice audio for \"\(g.title)\"?", button: "Clear", destructive: true) { clear(.clearAudio(g.id)) }
                }
                .buttonStyle(.text(t.coral)).disabled(g.inPlay)
            }
        }
    }

    private func clear(_ a: HubAction) { Task { _ = await session.send(a); await measure() } }
}

/// What the 16 LEDs are showing.
struct RingPicture: View {
    let pixels: [String]

    var body: some View {
        GeometryReader { geo in
            let r = min(geo.size.width, geo.size.height) / 2 - 12
            ForEach(pixels.indices, id: \.self) { i in
                let a = Double(i) / Double(max(1, pixels.count)) * 2 * .pi - .pi / 2
                Circle().fill(Color(hex: pixels[i])).overlay(Circle().strokeBorder(Color.white.opacity(0.15)))
                    .frame(width: 20, height: 20)
                    .shadow(color: Color(hex: pixels[i]), radius: pixels[i] == "#000000" ? 0 : 5)
                    .position(x: geo.size.width / 2 + CGFloat(cos(a)) * r, y: geo.size.height / 2 + CGFloat(sin(a)) * r)
            }
        }
        .accessibilityHidden(true)
    }
}

/// Tuning how each player's color looks on the real LEDs. The TV keeps its own colors.
struct RingColorsView: View {
    @Binding var cal: RingCalibration?
    @State private var gamma: Double?
    @State private var balance: [Double]?
    @State private var asking = false
    @State private var sendLater: Task<Void, Never>?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        Form {
            if let c = cal {
                Section {
                    ForEach([("R", "Red"), ("G", "Green"), ("B", "Blue"), ("Y", "Yellow")], id: \.0) { id, name in
                        HStack {
                            ColorPicker(name, selection: Binding(get: { Color(hex: c.colors[id] ?? "#888888") }, set: { pick(id, $0) }),
                                        supportsOpacity: false)
                            Button("Show") { show(c.colors[id] ?? "#ffffff") }.buttonStyle(.text())
                        }
                    }
                } footer: { Note("Show holds a color on the ring for 20 seconds. Changes are saved as you go.") }
                .listRowBackground(t.plum)
                Section {
                    slider("Gamma", gamma ?? c.gamma, 1...3.5, 0.1, String(format: "%.1f", gamma ?? c.gamma)) { gamma = $0 } done: {
                        if let g = gamma { save(["gamma": .double(g)]) }
                    }
                } footer: { Note("Higher is purer colors (weak channels fade out). 1.0 is off. The default is 2.6.") }
                .listRowBackground(t.plum)
                Section {
                    ForEach(0..<3, id: \.self) { i in
                        let v = (balance ?? c.balance).indices.contains(i) ? (balance ?? c.balance)[i] : 1
                        slider(["Red", "Green", "Blue"][i], v, 0.2...1, 0.05, "\(Int((v * 100).rounded()))%") { new in
                            var b = balance ?? c.balance
                            if b.indices.contains(i) { b[i] = new }
                            balance = b
                        } done: {
                            if let b = balance { save(["balance": .array(b.map(JSONValue.double))], thenShow: "#ffffff") }
                        }
                    }
                    Button("Show white") { show("#ffffff") }.buttonStyle(.textRow)
                } header: { Text("White balance") }
                .listRowBackground(t.plum)
                Section { Button("Reset to defaults", role: .destructive) { asking = true }.buttonStyle(.textRow) }.listRowBackground(t.plum)
            }
        }
        .themedForm(t)
        .navigationTitle("Ring colors").navigationBarTitleDisplayMode(.inline)
        .alert("Reset the ring colors to the defaults?", isPresented: $asking) {
            Button("Reset", role: .destructive) { save(["reset": true]) }
            Button("Cancel", role: .cancel) {}
        }
    }

    private func slider(_ title: String, _ value: Double, _ range: ClosedRange<Double>, _ step: Double, _ label: String,
                        set: @escaping (Double) -> Void, done: @escaping () -> Void) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack { Text(title); Spacer(); Text(label).monospacedDigit() }
            Slider(value: Binding(get: { min(max(value, range.lowerBound), range.upperBound) }, set: set), in: range, step: step) { Text(title) }
                onEditingChanged: { if !$0 { done() } }
        }
    }

    private func show(_ hex: String) { Task { await session.run { try await $0.showOnRing(hex) } } }

    /// The color picker reports every move: show it here at once, and save it when it settles.
    private func pick(_ id: String, _ color: Color) {
        let hex = color.hex
        cal?.colors[id] = hex
        sendLater?.cancel()
        sendLater = Task {
            try? await Task.sleep(for: .milliseconds(250))
            guard !Task.isCancelled else { return }
            save(["colors": .object([id: .string(hex)])], thenShow: hex)
        }
    }

    private func save(_ change: [String: JSONValue], thenShow hex: String? = nil) {
        Task {
            do {
                cal = try await session.api.calibrate(change)
                gamma = nil; balance = nil
            } catch { session.alert = error.localizedDescription }
            if let hex { show(hex) }
        }
    }
}

private extension Color {
    /// "#rrggbb" in sRGB.
    var hex: String {
        var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0
        UIColor(self).getRed(&r, green: &g, blue: &b, alpha: nil)
        let c = { (v: CGFloat) in Int((min(max(v, 0), 1) * 255).rounded()) }
        return String(format: "#%02x%02x%02x", c(r), c(g), c(b))
    }
}
