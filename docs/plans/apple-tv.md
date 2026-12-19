# Apple TV app: build plan

Status: **sections 1–4 done** (2026-12-19). Sections 5 and 6 remain, each a working stopping point.

Goal: the board on the TV without an HDMI cable from the Pi. The Pi stays on the network with the
buttons plugged in, and an Apple TV app shows the game. Buzz timing stays on the Pi (it
timestamps the buttons), so Wi-Fi lag can't make the game unfair; at worst the picture is a
fraction of a second late.

## Key decisions

| Choice | Decision | Why |
| --- | --- | --- |
| UI technology | Native SwiftUI | tvOS has no web view (no WKWebView), so the web TV page can't be wrapped. SwiftUI is the only practical choice |
| What the app does | Shows the game only. No answers, no judging; the host still uses the phone host page | Keeps the app small, and the hub the single source of truth |
| Data | The same WebSocket the web TV uses (`/ws?page=tv`), described in `docs/tv-protocol.md`. No new hub API | One protocol to keep working |
| Logic vs drawing | `appletv/BuzzardKit`, a Swift package with the state types, the screen rules (`Screen.from`), the connection and discovery. The app target only draws | The rules are unit-tested on every push (macOS CI) against real hub states (`appletv/Fixtures`) |
| Finding the hub | Bonjour `_buzzard._tcp` (already announced by the Pi), with manual entry as a fallback | Zero typing on a TV remote in the usual case |
| Sounds | Made in the app (AVAudioEngine tones and bells, like `static/sounds.js`) | Nothing to download, so it works offline |
| Theme art | Loaded from the hub (`theme.assets`), colors per theme id in the app | New themes on the hub show up without an app update (colors fall back to classic) |
| Distribution | Start with Xcode installing straight onto your Apple TV. TestFlight or the App Store later | Needs a free Apple ID; a paid developer account ($99/year) only for TestFlight and the App Store |

## Sections

1. **Protocol and logic (done).**
   - `docs/tv-protocol.md`: the contract.
   - `software/tools/tv_fixtures.py`: 14 real states from title to game end. A hub test keeps them
     current.
   - `appletv/BuzzardKit`: `HubState` (lenient decoding: unknown fields and phases never break
     it), `Screen` (one case per screen; a response appears only after the reveal),
     `HubConnection` (reconnects with backoff) and `HubDiscovery` (Bonjour).
   - CI job `appletv` (macOS): `swift test`, plus a tvOS build of the package.
2. **Xcode project and the first screen (done).** `appletv/BuzzardTV` ([README](../../appletv/BuzzardTV/README.md)).
   - `project.yml` for XcodeGen (the `.xcodeproj` and `Info.plist` are generated, not committed):
     tvOS 17 app `dev.buzzard.tv`, BuzzardKit as a local package, `appletv/Art` wired in (asset
     catalog, layered icon and Top Shelf, launch image, fonts in `UIAppFonts`). Info.plist has
     `NSLocalNetworkUsageDescription`, `NSBonjourServices` and `NSAllowsLocalNetworking`.
   - Hub picker on first launch: the Bonjour list (using the `https` TXT address when there is
     one), plus "Enter address" with the TV keyboard. Remembered in UserDefaults; Menu on the game
     returns to it.
   - "Connecting to Buzzard on buzzard…" while the socket is down.
   - The **board** from `Screen.board` (categories, values, used cells blank, the "<name> picks"
     tag) in the classic colors and Lilita One, filling the TV safe area. Other screens show a
     placeholder with their name until section 3.
   - Previews from `appletv/Fixtures`; `-fixture <name>` shows one in the Simulator without a hub.
     A UI test drives the remote against a hub given by `TEST_RUNNER_HUB_ADDRESS`.
   - CI: XcodeGen, then `xcodebuild build-for-testing` for the tvOS Simulator (still not needed
     by promote).
   - Checked in the tvOS Simulator against a real hub over HTTPS (found by Bonjour and entered by
     hand) and a local simulator hub over plain http.
   - Note: the Nunito TTFs carry the PostScript names `NunitoExtraLight-Bold`/`-Black` (from the
     hub's WOFF2); `Style.swift` uses those names.
3. **All game screens (done).**
   - BuzzardKit: `TVFrame` (header title and gold message, the scores strip, the transition
     key), `Addresses` (the shown address and the `/host` and `/connect` URLs), `Countdown`,
     `Money`; the state now reads `ring`, `leaderboard` and the real `network`
     (`{host, ip, https, hotspot}`; the fixtures had a made-up shape, fixed in
     `tv_fixtures.py`). Game-over standings keep a player who was wrong on the last clue.
   - Views: the title (join slots, QR cards made with CoreImage, the hotspot line), the board
     with header and scores, clue (countdown bar, the answering player's pill with avatar, the
     response only after the reveal), Daily Double, the Final category and clue, and game over
     (podium and all-time table). 0.3 s cross-fade when the screen changes, in place otherwise.
     Avatars come from the hub (WebP) through a disk `URLCache`.
   - Previews for every fixture. Checked all 14 in the Simulator, and live against a local
     simulator hub (countdown, avatars, scores).
   - Not done: snapshot tests (CI only builds the app; running a Simulator there isn't worth
     it yet). The AI pairing code isn't shown: the hub serves it only to its own browser.
     Theme art from the hub (logo, mascot, stage) is section 4; the bundled classic art is used.
4. **Theme and sound (done).**
   - BuzzardKit: `Synth` (sounds.js's tone and bell, band-limited square and sawtooth, seeded
     sleigh bells), `Sounds` (the table per `event.type`, per-player pitch, the Christmas
     replacements from `effects.js`), `EventPlayer` (each `event.seq` once, nothing on the state
     that arrives on connecting, nothing while sound is off, volume², the chime when the host
     changes the volume) and `Palette` (classic and christmas; unknown ids get classic).
   - App: every sound rendered at launch and played through `AVAudioEngine` (`.ambient`, four
     voices). Stage, logo and mascot from the hub, cached, reloaded when `theme.id` or `boot`
     changes, with the bundled art meanwhile. Christmas: gifts with ribbons and bows, snow on
     the categories, candy-cane stripes, the banner, falling snow, string lights. The ring (off,
     dim, solid, pulse) in the header, as the web TV draws it.
   - Checked live against a simulator hub: the Christmas look, a theme switch to classic and
     back, and the sounds each event triggers (from the app's log, `dev.buzzard.tv`/`sound`).
   - Not measured yet: CPU on an Apple TV HD with the snow (section 5's real-device test).
5. **Polish for a TV.**
   - Keep the screen awake during a game (`isIdleTimerDisabled`).
   - Top Shelf image, app icon layers.
   - Siri Remote: Menu returns to the hub picker; no other input needed.
   - Reconnect banner.
   - Test on a real Apple TV 4K over Wi-Fi, and measure state-to-screen latency.
6. **Distribution.** Sideloading from Xcode first (free Apple ID; the app expires after 7 days
   unless the account is paid). Then TestFlight for family devices, and possibly the App Store,
   with a privacy note (local network only, no data collected).

## What's needed from Jason

- A Mac with Xcode 16 or later, the Apple TV on the same network, and the Apple ID to sign with
  (for section 2 onward). Everything before that runs in CI.
- Later: whether to pay for the Apple Developer Program (TestFlight, App Store).

## Risks

- **Local network permission:** tvOS asks the first time the app looks for the hub. The app's
  Info.plist needs `NSLocalNetworkUsageDescription` and `NSBonjourServices` (`_buzzard._tcp`).
- **Plain http on the LAN:** connecting to `http://192.168.x.x` needs an App Transport Security
  exception. Hubs with HTTPS (`s1.buzzard.example.com`) don't; prefer the `https` TXT record.
- **Latency over Wi-Fi:** expected under 100 ms for a state message. Section 5 measures it.
- **Mac-only build:** the app can only be built on macOS (CI's macOS runner, or Jason's Mac). The
  hub side keeps working on Linux.
