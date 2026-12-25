import BuzzardKit
import Foundation
import Observation

/// The game's sounds and voice on this iPad or iPhone, while it shows the game itself (the same
/// players as the Apple TV app's). Silent the rest of the time.
@MainActor @Observable
final class CouchSound {
    private(set) var on = false
    let reading = ReadingAudio()

    @ObservationIgnored private var base: URL?
    @ObservationIgnored private let events = EventPlayer { SoundBank.shared.play($0) }
    @ObservationIgnored private lazy var reader = ReadPlayer { [weak self] action in
        guard let self, let base = self.base else { return }
        self.reading.handle(action, base: base)
    }

    /// `state`: what's on now, so that only what happens from here on is heard.
    func turn(on: Bool, state: HubState?, base: URL) {
        guard on != self.on else { return }
        self.on = on
        reset()
        if on, let state { update(state, base: base) }
    }

    func update(_ s: HubState, base: URL) {
        guard on else { return }
        self.base = base
        SoundBank.shared.prepare(s.theme?.id ?? "classic")
        events.update(s)
        reader.update(s)
    }

    /// After a drop, or in the background: quiet, and nothing is played twice on return.
    func reset() {
        events.reset()
        reader.reset()
        reading.stop()
    }
}
