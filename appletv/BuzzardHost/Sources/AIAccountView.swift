import BuzzardKit
import Network
import SafariServices
import SwiftUI

/// The owner's AI account, which writes new games (docs/make-a-game.md): a ChatGPT plan, or a Claude
/// or OpenAI key. Connecting it, and in Settings also the model, the daily limit and disconnecting.
struct AIAccountView: View {
    let state: HostState
    var inSettings = false
    @State private var account: AIAccount?
    @State private var models: GameModels?
    @State private var problem: String?
    @State private var page: SignInPage?
    @State private var catcher: SignInCatcher?
    @State private var started = false              // the browser was open: it may need the pasted address
    @State private var address = ""
    @State private var key = ""                     // only until it is sent to the hub
    @State private var working = false
    @State private var ask: Ask?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    private struct SignInPage: Identifiable { let url: URL; var id: URL { url } }

    var body: some View {
        Form {
            if state.maker?.connected == true { signedIn } else { signedOut }
            if let problem { Section { Note(problem, bad: true) }.listRowBackground(t.plum) }
        }
        .themedForm(t)
        .navigationTitle(inSettings ? "Your AI account" : "Make a new game").navigationBarTitleDisplayMode(.inline)
        .confirms($ask)
        .task(id: [state.maker?.connected.description, state.maker?.ai]) { await load() }
        .sheet(item: $page, onDismiss: { catcher?.stop(); catcher = nil }) { p in
            SafariView(url: p.url).ignoresSafeArea()
        }
    }

    @ViewBuilder private var signedOut: some View {
        Section {
            Button("Continue with ChatGPT", action: signIn).buttonStyle(.chunky(.gold)).disabled(working).padding(.vertical, 4)
            if working { ProgressView() }
        } footer: {
            Note("Sign in once and Buzzard can write new games for you. It needs a ChatGPT Plus or Pro plan, and games count toward that plan's usage.")
        }
        .listRowBackground(t.plum)
        if started {
            Section {
                TextField("127.0.0.1:1455/auth/callback?…", text: $address)
                    .textInputAutocapitalization(.never).autocorrectionDisabled().keyboardType(.URL)
                    .accessibilityLabel("Sign-in address")
                    .submitLabel(.go).onSubmit { if !address.isEmpty, !working { finish(address) } }
                Button("Connect") { finish(address) }.buttonStyle(.textRow).disabled(address.isEmpty || working)
            } header: { Text("Signed in, but nothing happened?") } footer: {
                Note("If the last page couldn't load, copy its whole address (it starts with 127.0.0.1) and paste it here. Don't share it with anyone.")
            }
            .listRowBackground(t.plum)
        }
        Section {
            SecureField("sk-…", text: $key)
                .textInputAutocapitalization(.never).autocorrectionDisabled().accessibilityLabel("API key")
                .submitLabel(.go).onSubmit(useKey)      // the keyboard can cover the button on an iPad held sideways
            Button("Connect the key", action: useKey).buttonStyle(.textRow)
                .disabled(key.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || working)
            Link("Get a Claude key", destination: URL(string: "https://platform.claude.com/settings/keys")!).buttonStyle(.textRow)
            Link("Get an OpenAI key", destination: URL(string: "https://platform.openai.com/api-keys")!).buttonStyle(.textRow)
        } header: { Text("Or use a Claude or OpenAI API key") } footer: {
            Note("Each game is billed to that account, usually well under a dollar. A Claude subscription can't be used directly. The key is kept on the hub, not on this device.")
            if session.hub.url.scheme != "https" {
                Note("This hub is connected without encryption, so the key crosses your Wi-Fi unprotected.", bad: true)
            }
        }
        .listRowBackground(t.plum)
    }

    @ViewBuilder private var signedIn: some View {
        Section {
            LabeledContent(account?.provider == "chatgpt" ? "Using ChatGPT plan" : "Using \(account?.name ?? state.maker?.ai ?? "")", value: account?.account ?? "")
            if let m = models {
                HubValue(value: m.chosen, send: { id in
                    guard await session.send(.settings("game_model", .string(id))) else { return false }
                    models?.chosen = id
                    return true
                }) { pick in
                    Picker("AI model", selection: pick) {
                        Text("Automatic").tag("")
                        ForEach(m.models) { Text($0.name).tag($0.id) }
                        if !pick.wrappedValue.isEmpty, !m.models.contains(where: { $0.id == pick.wrappedValue }) {
                            Text("Not available now").tag(pick.wrappedValue)
                        }
                    }
                }
            }
            HubSlider(title: "Games a day, at most", value: state.game.settings.gamesPerDay, range: 0...50, step: 1, label: { "\($0)" }) {
                await session.send(.settings("games_per_day", .int($0)))
            }
            if let u = account.flatMap({ URL(string: $0.usageURL) }) { Link("Manage usage", destination: u).buttonStyle(.textRow) }
            Button("Disconnect", role: .destructive) {
                ask = Ask(title: "Disconnect this AI account?", message: "Your games stay.", button: "Disconnect", destructive: true, action: disconnect)
            }
            .buttonStyle(.textRow)
        } footer: { Note("Anyone on your home network can make games, up to this many a day.") }
        .listRowBackground(t.plum)
    }

    private func load() async {
        do {
            account = try await session.api.aiAccount()
            models = nil
            if account?.connected == true { models = try await session.api.gameModels() }
            problem = nil
        } catch is CancellationError {
        } catch { problem = error.localizedDescription }
    }

    private func signIn() {
        working = true; problem = nil
        Task {
            do {
                let url = try await session.api.startSignIn()
                // Without it (the port is taken) the pasted address still works.
                catcher = SignInCatcher { reply in
                    page = nil
                    finish(reply)
                }
                page = SignInPage(url: url)
                started = true
            } catch { problem = error.localizedDescription }
            working = false
        }
    }

    private func finish(_ reply: String) {
        working = true; problem = nil
        Task {
            do {
                try await session.api.finishSignIn(reply)
                started = false
            } catch { problem = error.localizedDescription }
            address = ""; working = false
        }
    }

    private func useKey() {
        let k = key.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !k.isEmpty, !working else { return }
        hideKeyboard()
        working = true; problem = nil
        Task {
            do {
                try await session.api.useKey(k)
                key = ""
            } catch { problem = error.localizedDescription }
            working = false
        }
    }

    private func disconnect() {
        Task {
            do {
                if try await session.api.disconnectAI().confirmed != true {
                    // Not `problem`: the page reloads now and would clear it.
                    session.alert = "Signed out here, but ChatGPT didn't confirm it. You can also remove Buzzard in ChatGPT's settings."
                }
            } catch { problem = error.localizedDescription }
        }
    }
}

private struct SafariView: UIViewControllerRepresentable {
    let url: URL
    func makeUIViewController(context: Context) -> SFSafariViewController { SFSafariViewController(url: url) }
    func updateUIViewController(_ c: SFSafariViewController, context: Context) {}
}

/// Listens on this device only, while the sign-in page is open, for ChatGPT sending the browser
/// back, so nobody has to copy that address by hand.
@MainActor
private final class SignInCatcher {
    private let listener: NWListener
    private var got: ((String) -> Void)?

    init?(_ got: @escaping (String) -> Void) {
        let p = NWParameters.tcp
        p.allowLocalEndpointReuse = true
        p.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: SignInReply.port)!)
        guard let l = try? NWListener(using: p) else { return nil }
        listener = l
        self.got = got
        l.newConnectionHandler = { [weak self] c in
            c.start(queue: .main)
            c.receive(minimumIncompleteLength: 1, maximumLength: 16384) { [weak self] data, _, _, _ in
                let reply = data.flatMap(SignInReply.address)
                let text = reply == nil ? "" : "<!DOCTYPE html><meta name=viewport content='width=device-width'><p style='font:18px sans-serif'>Done. Go back to the Buzzard app."
                let head = "HTTP/1.1 \(reply == nil ? "404 Not Found" : "200 OK")\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: \(text.utf8.count)\r\nConnection: close\r\n\r\n"
                c.send(content: Data((head + text).utf8), completion: .contentProcessed { _ in c.cancel() })
                guard let reply else { return }
                Task { @MainActor [weak self] in self?.deliver(reply) }
            }
        }
        l.start(queue: .main)
    }

    private func deliver(_ reply: String) {
        got?(reply)
        got = nil                       // the code works once
        stop()
    }

    func stop() { listener.cancel() }
}
