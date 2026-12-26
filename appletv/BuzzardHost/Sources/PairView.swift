import BuzzardKit
import SwiftUI

/// Only paired phones can host this hub, and this device isn't one yet: the code from the TV.
struct PairView: View {
    let session: HostSession
    let leave: () -> Void
    @State private var code = ""
    @State private var problem: String?
    @State private var pairing = false
    @FocusState private var typing: Bool
    @Environment(\.colors) private var t

    var body: some View {
        ScrollView {
            VStack(spacing: 16) {
                Image("Logo").resizable().scaledToFit().frame(maxWidth: 240)
                Text("Pair to host").font(.lilita(28)).foregroundStyle(t.gold)
                Text("Enter the 6-digit code from the TV. You only do this once on this device.")
                    .multilineTextAlignment(.center)
                TextField("000000", text: $code)
                    .keyboardType(.numberPad).textContentType(.oneTimeCode)
                    .font(.lilita(34)).multilineTextAlignment(.center)
                    .padding(12)
                    .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(t.muted, lineWidth: 2))
                    .focused($typing)
                    .accessibilityLabel("Code from the TV")
                    .onChange(of: code) { _, new in
                        if new.count > 6 { code = String(new.prefix(6)) }
                        // By itself, since an iPad's number pad pops up over the button.
                        else if new.count == 6, !pairing { pair() }
                    }
                if let problem { Note(problem, bad: true).multilineTextAlignment(.center) }
                Button(pairing ? "Pairing…" : "Pair", action: pair).buttonStyle(.chunky(.gold))
                    .disabled(pairing || code.count < 6)
                Note("No TV? A phone that's already paired shows the code under Settings, Who can host.")
                    .multilineTextAlignment(.center)
                Button("Choose another hub", action: leave).buttonStyle(.chunky(small: true, fill: false)).padding(.top, 12)
            }
            .frame(maxWidth: 360)
            .padding(24)
            .frame(maxWidth: .infinity)
        }
        .scrollDismissesKeyboard(.interactively)
        .foregroundStyle(t.cream)
        .onAppear { typing = true }
    }

    private func pair() {
        pairing = true
        Task {
            problem = await session.pair(code: code)        // paired: the hub's next state replaces this screen
            if problem != nil { code = "" }                 // ready for another try
            pairing = false
        }
    }
}

/// Settings, Who can host: everyone at home, or only paired phones.
struct PhoneSettings: View {
    let state: HostState
    @State private var paired: PairedPhones?
    @State private var code: String?
    @State private var problem: String?
    @State private var ask: Ask?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        Form {
            if let on = state.game.settings.pairToHost ?? paired?.on {
                Section {
                    Toggle("Only paired phones", isOn: Binding(get: { on }, set: change))
                } footer: {
                    Note("Off: anyone on your home network can host, change settings and see the answers. On: only phones, tablets and computers paired once with the code on the TV. Turning it on pairs this one.")
                }
                .listRowBackground(t.plum)
                if on { phones }
            } else if problem == nil {
                ProgressView().listRowBackground(t.plum)
            }
            if let problem { Section { Note(problem, bad: true) }.listRowBackground(t.plum) }
        }
        .confirms($ask)
        .task(id: state.game.settings.pairToHost) { await load() }
        .refreshable { await load() }
    }

    @ViewBuilder private var phones: some View {
        Section {
            LabeledContent("Code for another phone") { Text(code ?? "On the TV").font(.lilita(22)).foregroundStyle(t.gold) }
        } footer: {
            Note("Enter it in the Buzzard app there, or at \(session.hub.url.appendingPathComponent("host").absoluteString) in a browser.")
        }
        .listRowBackground(t.plum)
        Section("Paired") {
            ForEach(paired?.phones ?? []) { p in
                let me = p.id == paired?.you
                HStack {
                    Text(p.name)
                    Spacer()
                    if me { Note("This one") }
                    Button("Remove") {
                        ask = Ask(title: me ? "Remove this device?" : "Remove \"\(p.name)\"?",
                                  message: me ? "You need the code from the TV to host from it again." : "It can't host any more until it's paired again.",
                                  button: "Remove", destructive: true) { remove(p) }
                    }
                    .buttonStyle(.text(t.coral))
                    .accessibilityLabel("Remove \(p.name)")
                }
            }
        }
        .listRowBackground(t.plum)
    }

    private func load() async {
        do {
            let p = try await session.api.phones()
            paired = p
            code = p.on ? try? await session.api.pairingCode() : nil
            problem = nil
        } catch is CancellationError {
        } catch HubError.refused where state.game.settings.pairToHost == nil {
            problem = "This hub needs an update first. It updates by itself when no game is on."
        } catch { problem = error.localizedDescription }
    }

    private func change(_ on: Bool) {
        let go = {
            _ = Task {
                problem = await session.onlyPairedPhones(on)
                if problem == nil { await load() }
            }
        }
        guard !on else { return go() }
        ask = Ask(title: "Let everyone host?", message: "Anyone on your home network can then host and change settings.",
                  button: "Let everyone host") { go() }
    }

    private func remove(_ p: Agent) {
        Task {
            problem = await session.run(quiet: true) { try await $0.removePhone(p.id) }
            if p.id != paired?.you { await load() }
        }
    }
}
