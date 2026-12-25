import BuzzardKit
import SwiftUI

/// First launch (and after "Choose another hub"): the hubs Bonjour finds, or an address by hand.
struct HubPickerView: View {
    let onChoose: (SavedHub) -> Void

    @State private var found: [HubDiscovery.Found] = []
    @State private var discovery = HubDiscovery()
    @State private var resolving: String?
    @State private var failed: String?
    @State private var typed = ""
    @Environment(\.colors) private var t
    @Environment(\.changeMode) private var changeMode

    var body: some View {
        Form {
            Section {
                VStack(spacing: 12) {
                    Image("Logo").resizable().scaledToFit().frame(maxWidth: 260)
                    Text("Choose your Buzzard hub").font(.lilita(24)).foregroundStyle(t.gold)
                }
                .frame(maxWidth: .infinity)
                .listRowBackground(Color.clear)
            }
            Section {
                ForEach(found, id: \.self) { hub in
                    Button { pick(hub) } label: {
                        HStack {
                            VStack(alignment: .leading) {
                                Text(hub.name).font(.nunito(17, bold: true)).foregroundStyle(t.cream)
                                if let host = hub.preferredURL?.host { Note(host) }
                            }
                            Spacer()
                            if resolving == hub.name { ProgressView() } else { Image(systemName: "chevron.right") }
                        }
                    }
                    .disabled(resolving != nil)
                }
                if found.isEmpty {
                    HStack(spacing: 12) { ProgressView(); Text("Looking for hubs on this Wi-Fi…") }
                }
            } header: { Text("On this network") } footer: {
                Note("The hub must be on, and this device on the same Wi-Fi. If iOS asked about your local network, Buzzard Host needs it: Settings app, Privacy & Security, Local Network.")
            }
            .listRowBackground(t.plum)
            Section {
                TextField("buzzard.local, an IP, or https://…", text: $typed)
                    .textInputAutocapitalization(.never).autocorrectionDisabled().keyboardType(.URL)
                    .submitLabel(.go).onSubmit(enter)
                Button("Connect", action: enter).buttonStyle(.textRow).disabled(typed.trimmingCharacters(in: .whitespaces).isEmpty)
            } header: { Text("Or type its address") } footer: {
                if let failed { Note(failed, bad: true) }
            }
            .listRowBackground(t.plum)
            Section {
                Button(PlayMode.alone.title) { changeMode(.alone) }.buttonStyle(.textRow)
                Button("Back to the start") { changeMode(nil) }.buttonStyle(.textRow)
            } header: { Text("No hub here?") } footer: { Note(PlayMode.alone.about) }
            .listRowBackground(t.plum)
        }
        .themedForm(t)
        .onAppear {
            discovery.start { list in Task { @MainActor in found = list } }
        }
        .onDisappear { discovery.stop() }
    }

    private func pick(_ hub: HubDiscovery.Found) {
        resolving = hub.name
        failed = nil
        Task {
            let url = await HubDiscovery.resolve(hub)
            resolving = nil
            if let url { onChoose(SavedHub(name: hub.name, url: url, id: hub.txt["id"])) }
            else { failed = "Couldn't reach \(hub.name). Try again, or type its address." }
        }
    }

    private func enter() {
        if let hub = SavedHub.from(typed: typed) { onChoose(hub) }
        else { failed = "That doesn't look like an address. Try buzzard.local." }
    }
}

#if DEBUG
#Preview("Hub picker") { HubPickerView { _ in }.preferredColorScheme(.dark) }
#endif
