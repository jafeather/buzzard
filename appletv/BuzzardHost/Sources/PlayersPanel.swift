import BuzzardKit
import PhotosUI
import SwiftUI

/// Names and pictures; who's in before the game, and scores during it.
struct PlayersPanel: View {
    let game: GameState
    let ask: (Ask) -> Void
    @State private var photoFor: Player?
    @State private var picking = false
    @State private var photo: PhotosPickerItem?
    @Environment(HostSession.self) private var session
    @Environment(\.colors) private var t

    var body: some View {
        Panel(title: "Players") {
            if let hint { Note(hint) }
            ForEach(game.players) { p in
                HStack(spacing: 10) {
                    avatar(p)
                    NameField(player: p)
                    trailing(p)
                }
                .opacity(game.started && !p.playing && !p.hosting ? 0.45 : 1)
            }
        }
        .photosPicker(isPresented: $picking, selection: $photo, matching: .images)
        .onChange(of: photo) { _, item in
            guard let item, let player = photoFor else { return }
            photo = nil
            Task { await upload(item, for: player) }
        }
    }

    private var hint: String? {
        if game.ladder != nil {
            return game.started ? nil : "One player at a time: they press their button, or tap Hot seat. Nobody seated: you can still play, but it isn't saved."
        }
        if game.started { return game.players.contains { !$0.playing && !$0.hosting } ? "Players marked \"out\" sit this game out." : nil }
        return game.players.contains(where: \.joined) ? "Only checked-in players play. Players press their button to join, or tap In or Out."
            : "Players press their button on the title screen to join. If nobody does, everyone plays."
    }

    @ViewBuilder private func trailing(_ p: Player) -> some View {
        if p.hosting {
            Tag(text: "hosting")
            score(p)
        } else if !game.started {
            if game.match != nil { score(p) }
            let title = game.ladder != nil ? (p.joined ? "Hot seat ✓" : "Hot seat") : p.joined ? "In ✓" : "Out"
            Button(title) { session.act(.join(p.id, !p.joined)) }
                .buttonStyle(.chunky(p.joined ? .right : .plain, small: true, fill: false))
                .accessibilityLabel("\(p.name): \(title)")
        } else if !p.playing {
            Text(game.ladder == nil ? "out" : "").foregroundStyle(t.muted)
        } else {
            score(p)
            if game.ladder == nil {
                Button("−") { session.act(.adjust(p.id, -100)) }
                    .buttonStyle(.chunky(small: true, fill: false)).accessibilityLabel("Take 100 from \(p.name)")
                Button("+") { session.act(.adjust(p.id, 100)) }
                    .buttonStyle(.chunky(small: true, fill: false)).accessibilityLabel("Give \(p.name) 100")
            }
        }
    }

    private func score(_ p: Player) -> some View {
        Text(Money.format(p.score)).font(.nunito(17, bold: true)).monospacedDigit().lineLimit(1).minimumScaleFactor(0.7)
            .accessibilityIdentifier("score-\(p.id)")
    }

    // MARK: pictures

    private static let defaultNames = ["Red", "Green", "Blue", "Yellow"]

    @ViewBuilder private func avatar(_ p: Player) -> some View {
        let face = Avatar(path: p.avatar, color: p.color, size: 40, border: 3)
        if p.avatar != nil {
            Menu {
                Button("New picture", systemImage: "photo") { pickPicture(p) }
                Button("Remove picture", systemImage: "trash", role: .destructive) {
                    Task { await session.run { try await $0.removeAvatar(p.id) } }
                }
            } label: { face }
            .accessibilityLabel("\(p.name)'s picture")
        } else {
            Button {
                if Self.defaultNames.contains(p.name) {
                    session.alert = "Type this player's name first: pictures are saved with the name."
                } else { pickPicture(p) }
            } label: { face }
            .buttonStyle(.plain)
            .accessibilityLabel("Add a picture for \(p.name)")
        }
    }

    private func pickPicture(_ p: Player) { photoFor = p; picking = true }

    private func upload(_ item: PhotosPickerItem, for p: Player) async {
        guard let data = try? await item.loadTransferable(type: Data.self), let jpeg = Self.jpeg(data) else {
            session.alert = "Couldn't read that picture."
            return
        }
        await session.run { try await $0.setAvatar(p.id, jpeg: jpeg) }
    }

    /// The hub can't read an iPhone's HEIC photos, and needs a small picture: a JPEG, upright,
    /// at most 1024 pixels on the long side.
    private static func jpeg(_ data: Data) -> Data? {
        guard let image = UIImage(data: data), image.size.width > 0, image.size.height > 0 else { return nil }
        let k = min(1, 1024 / max(image.size.width, image.size.height))
        let size = CGSize(width: image.size.width * k, height: image.size.height * k)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        return UIGraphicsImageRenderer(size: size, format: format)
            .jpegData(withCompressionQuality: 0.85) { _ in image.draw(in: CGRect(origin: .zero, size: size)) }
    }
}

/// A player's name, saved on Return or when the host taps elsewhere.
private struct NameField: View {
    let player: Player
    @State private var text = ""
    @FocusState private var focused: Bool
    @Environment(HostSession.self) private var session

    var body: some View {
        TextField("Name", text: $text)
            .textFieldStyle(.roundedBorder)
            .textInputAutocapitalization(.words).autocorrectionDisabled()
            .submitLabel(.done)
            .focused($focused)
            .onAppear { text = player.name }
            .onChange(of: player.name) { _, name in if !focused { text = name } }
            .onChange(of: focused) { _, now in if !now { save() } }
            .accessibilityLabel("Name of the \(Self.colors[player.id] ?? "") player")
            .accessibilityIdentifier("name-\(player.id)")
    }

    private static let colors = ["R": "red", "G": "green", "B": "blue", "Y": "yellow"]

    private func save() {
        guard text != player.name else { return }
        Task { if !(await session.send(.name(player.id, text))) { text = player.name } }
    }
}
