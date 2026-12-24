import BuzzardKit
import SwiftUI

/// Shown until the hub's first state arrives, and whenever the connection drops (HubConnection
/// keeps retrying by itself).
struct ConnectingView: View {
    let hub: SavedHub
    let problem: String?

    var body: some View {
        VStack(spacing: 36) {
            Image("Logo").resizable().scaledToFit().frame(width: 560)
            HStack(spacing: 24) {
                ProgressView()
                Text("Connecting to \(hub.name)…").font(.display(54)).foregroundStyle(Color.cream).inkShadow()
            }
            Text(hub.url.absoluteString).font(.body(30)).foregroundStyle(Color.zap)
            if let problem {
                Text(problem).font(.body(26)).foregroundStyle(Color.cream.opacity(0.6))
                    .multilineTextAlignment(.center).frame(maxWidth: 1200)
            }
            Spacer().frame(height: 20)
            Text("Press Menu to choose another hub").font(.body(26)).foregroundStyle(Color.cream.opacity(0.6))
        }
    }
}

#if DEBUG
#Preview("Connecting") {
    ZStack {
        StageBackground()
        ConnectingView(hub: Fixtures.hub, problem: "Could not connect to the server.")
    }
}
#endif
