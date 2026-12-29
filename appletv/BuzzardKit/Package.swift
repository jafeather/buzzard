// swift-tools-version:5.9
// BuzzardKit: everything the Buzzard TV app needs that isn't drawing. The hub's state as Swift types,
// the rules for what each screen shows, the WebSocket connection and Bonjour discovery.
// It builds for tvOS, iOS and macOS, and its tests run with `swift test` on a Mac (CI does this).
import PackageDescription

let package = Package(
    name: "BuzzardKit",
    platforms: [.tvOS(.v17), .iOS(.v17), .macOS(.v14)],
    products: [.library(name: "BuzzardKit", targets: ["BuzzardKit"])],
    targets: [
        .target(name: "BuzzardKit", resources: [.process("Resources")]),
        .testTarget(name: "BuzzardKitTests", dependencies: ["BuzzardKit"]),
    ]
)
