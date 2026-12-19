# Apple TV app: build plan

Status: **section 1 done** (2026-12-19). Sections 2–6 remain, each a working stopping point.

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
2. **Xcode project and the first screen.**
   - `appletv/BuzzardTV.xcodeproj`: tvOS 17 app target, depending on BuzzardKit through a local
     package reference. Generate it with XcodeGen (`project.yml`), so the project file isn't
     hand-edited.
   - Hub picker on first launch (Bonjour list, plus "enter address" with the TV keyboard),
     remembered in UserDefaults.
   - Connection screen and status ("Connecting to Buzzard on buzzard…").
   - The **board** screen, drawn from `Screen.board`, at 1920×1080 with safe-area margins.
   - CI: `xcodebuild` for the tvOS Simulator.
3. **All game screens.** The title (joined players, QR codes for `/host` and `/connect` made
   on the device with CoreImage), clue (countdown bar from `deadline`), answering (player color
   and name), reveal, Daily Double, the Final category and clue, and the results. Cross-fades
   between screens like the web TV. Snapshot tests per fixture, if they prove cheap on CI.
4. **Theme and sound.**
   - Stage, logo and mascot from the hub, cached, reloaded when `theme.id` or `boot` changes.
   - Color palettes for `classic` and `christmas`.
   - Sounds from `event.type` (play each `event.seq` once), using the hub's volume and sound
     on/off settings.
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
  exception. Hubs with HTTPS (`s1.buzzard.f5r.dev`) don't; prefer the `https` TXT record.
- **Latency over Wi-Fi:** expected under 100 ms for a state message. Section 5 measures it.
- **Mac-only build:** the app can only be built on macOS (CI's macOS runner, or Jason's Mac). The
  hub side keeps working on Linux.
