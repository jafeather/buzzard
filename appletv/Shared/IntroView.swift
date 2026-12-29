import AVFoundation
import BuzzardKit
import SwiftUI

/// The startup intro (BuzzardKit's `Intro`) over the app, which is already getting ready behind it.
/// Any button on the remote, or a tap, skips it. It ends by itself, and at once if a game turns out to
/// be on, so an app that restarts in the middle of one doesn't keep the players waiting.
struct IntroView: View {
    let timeline: Intro.Timeline
    let gameRunning: Bool
    let done: () -> Void

    @State private var show: Show?
    @State private var over = false
    @Environment(\.displayScale) private var displayScale
    @Environment(\.scenePhase) private var scenePhase

    /// What's needed to play it, once it's ready.
    private struct Show {
        let intro: Intro
        let start: Date
        let stopMusic: () -> Void
    }

    /// Whether to play it at this launch. Not with Reduce Motion on, nor for tests and screenshots
    /// (Debug builds): those say `-connect`, `-fixture` or `-local`. `-intro YES` or `NO` decides either way.
    @MainActor static var shouldPlay: Bool {
        #if DEBUG
        let defaults = UserDefaults.standard
        if defaults.object(forKey: "intro") != nil { return defaults.bool(forKey: "intro") }
        if ["connect", "fixture", "local"].contains(where: { defaults.string(forKey: $0) != nil }) { return false }
        #endif
        return !UIAccessibility.isReduceMotionEnabled
    }

    var body: some View {
        GeometryReader { geo in
            let size = Intro.size(screenWidth: Int((geo.size.width * displayScale).rounded()),
                                  screenHeight: Int((geo.size.height * displayScale).rounded()))
            ZStack {
                if let show {
                    TimelineView(.animation) { tl in
                        if let image = Self.image(show.intro.frame(at: max(0, tl.date.timeIntervalSince(show.start)),
                                                                   width: size.width, height: size.height)) {
                            // Whole multiples of the screen's own pixels, unsmoothed: crisp squares.
                            Image(decorative: image, scale: 1).resizable().interpolation(.none)
                                .frame(width: CGFloat(size.width * size.scale) / displayScale,
                                       height: CGFloat(size.height * size.scale) / displayScale)
                        }
                    }
                } else {
                    Color.night                         // for the moment it takes to make the music
                }
            }
            .frame(width: geo.size.width, height: geo.size.height)
        }
        .ignoresSafeArea()
        .modifier(SkipControls(skip: finish))
        .task { await play() }
        .onChange(of: gameRunning, initial: true) { _, on in if on { finish() } }
        .onChange(of: scenePhase) { _, phase in if phase == .background { finish() } }
    }

    private func play() async {
        let timeline = timeline
        let made = await Task.detached(priority: .userInitiated) { () -> (Intro, [Float])? in
            #if os(tvOS)
            let intro = Intro(timeline, press: true)
            #else
            let intro = Intro(timeline, press: false)
            #endif
            return intro.map { ($0, Sounds.intro(timeline)) }
        }.value
        guard !over else { return }
        guard let (intro, music) = made else { return finish() }
        #if os(tvOS)
        let stop = SoundBank.shared.playIntro(music, volume: 0.6)
        #else
        let stop = QuietSound.play(music, volume: 0.6)
        #endif
        show = Show(intro: intro, start: .now, stopMusic: stop)
        try? await Task.sleep(for: .seconds(timeline.end))
        finish(stopMusic: false)                        // let the last note ring out
    }

    private func finish() { finish(stopMusic: true) }

    private func finish(stopMusic: Bool) {
        guard !over else { return }
        over = true
        if stopMusic { show?.stopMusic() }
        done()
    }

    private static func image(_ p: Intro.Picture) -> CGImage? {
        let data = p.pixels.withUnsafeBytes { Data($0) }
        guard let provider = CGDataProvider(data: data as CFData), let space = CGColorSpace(name: CGColorSpace.sRGB) else { return nil }
        return CGImage(width: p.width, height: p.height, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: p.width * 4,
                       space: space, bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
                       provider: provider, decode: nil, shouldInterpolate: false, intent: .defaultIntent)
    }
}

private struct SkipControls: ViewModifier {
    let skip: () -> Void
    @FocusState private var focused: Bool

    func body(content: Content) -> some View {
        #if os(tvOS)
        content
            .focusable()
            .focusEffectDisabled()
            .focused($focused)
            .onAppear { focused = true }
            .onTapGesture(perform: skip)                // the clickpad's middle
            .onPlayPauseCommand(perform: skip)
            .onExitCommand(perform: skip)
            .accessibilityLabel("Buzzard. Press any button to skip the intro.")
        #else
        content
            .contentShape(Rectangle())
            .onTapGesture(perform: skip)
            .accessibilityElement()
            .accessibilityLabel("Skip the intro")
            .accessibilityAddTraits(.isButton)
            .accessibilityAction(.default, skip)
        #endif
    }
}

#if os(iOS)
/// The intro's music as a system sound, which the ring switch and Silent Mode turn off: opening the
/// app in a quiet room shouldn't play a fanfare. The game's own sounds play regardless (SoundBank).
@MainActor
private enum QuietSound {
    static func play(_ samples: [Float], volume: Float) -> () -> Void {
        let url = URL.temporaryDirectory.appending(path: "intro.wav")
        var id: SystemSoundID = 0
        guard (try? Synth.wav(samples, volume: volume).write(to: url)) != nil,
              AudioServicesCreateSystemSoundID(url as CFURL, &id) == kAudioServicesNoError else { return {} }
        AudioServicesPlaySystemSound(id)
        return { AudioServicesDisposeSystemSoundID(id) }    // stops it too
    }
}
#endif
