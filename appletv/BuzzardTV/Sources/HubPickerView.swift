import BuzzardKit
import SwiftUI

/// First launch (and after Menu): the hubs Bonjour finds on the network, plus "Enter address".
struct HubPickerView: View {
    let onChoose: (SavedHub) -> Void

    @State private var found: [HubDiscovery.Found] = []
    @State private var discovery = HubDiscovery()
    @State private var resolving: String?
    @State private var failed: String?
    @State private var typed = ""
    @State private var typing = false
    @FocusState private var fieldFocused: Bool

    var body: some View {
        VStack(spacing: 40) {
            Image("Logo").resizable().scaledToFit().frame(width: 480)
            Text("Choose your Buzzard hub").font(.display(60)).foregroundStyle(Color.gold).inkShadow(5)

            VStack(spacing: 22) {
                if found.isEmpty {
                    HStack(spacing: 20) {
                        ProgressView()
                        Text("Looking for hubs on this network…").font(.body(32)).foregroundStyle(Color.cream)
                    }
                    .frame(height: 90)
                }
                ForEach(found, id: \.self) { hub in
                    Button { pick(hub) } label: {
                        HStack {
                            Text(hub.name).font(.body(34, bold: true))
                            Spacer()
                            if resolving == hub.name { ProgressView() }
                            else if let u = hub.preferredURL { Text(u.host ?? "").font(.body(26)) }
                        }
                        .frame(width: 960)
                    }
                }
                if typing {
                    TextField("buzzard.local, an IP, or https://…", text: $typed)
                        .font(.body(34))
                        .frame(width: 1000)
                        .focused($fieldFocused)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .keyboardType(.URL)
                        .onSubmit(enter)
                } else {
                    Button { typing = true; fieldFocused = true } label: {
                        Text("Enter address").font(.body(34, bold: true)).frame(width: 960)
                    }
                }
            }
            if let failed {
                Text(failed).font(.body(28)).foregroundStyle(Color.coral)
            }
        }
        .onAppear {
            discovery.start { list in
                Task { @MainActor in found = list }
            }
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
            else { failed = "Couldn't reach \(hub.name). Try again, or enter its address." }
        }
    }

    private func enter() {
        if let hub = SavedHub.from(typed: typed) { onChoose(hub) }
        else { failed = "That doesn't look like an address. Try buzzard.local." }
    }
}

#if DEBUG
#Preview("Hub picker") {
    ZStack {
        StageBackground()
        HubPickerView { _ in }
    }
}
#endif
