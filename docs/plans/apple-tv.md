# Apple TV app: build plan

Status: **sections 1–4 done, section 5 built** (2026-12-19); section 5's real-TV measurements and section 6 remain.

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
   - `software/tools/tv_fixtures.py`: 14 real states from title to game end (and 12 of a quiz ladder since). A hub test keeps them
     current.
   - `appletv/BuzzardKit`: `HubState` (lenient decoding: unknown fields and phases never break
     it), `Screen` (one case per screen; a response appears only after the reveal),
     `HubConnection` (reconnects with backoff) and `HubDiscovery` (Bonjour).
   - CI job `appletv` (macOS): `swift test`, plus a tvOS build of the package.
2. **Xcode project and the first screen (done).** `appletv/BuzzardTV` ([README](../../appletv/BuzzardTV/README.md)).
   - `project.yml` for XcodeGen (the `.xcodeproj` and `Info.plist` are generated, not committed):
     tvOS 17 app (bundle id `dev.buzzard.host` since TestFlight, shared with the iPhone and iPad app), BuzzardKit as a local package, `appletv/Art` wired in (asset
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
     changes the volume) and `Palette` (classic, christmas and newyear; unknown ids get classic).
   - App: every sound rendered at launch and played through `AVAudioEngine` (`.ambient`, four
     voices). Stage, logo and mascot from the hub, cached, reloaded when `theme.id` or `boot`
     changes, with the bundled art meanwhile. Christmas: gifts with ribbons and bows, snow on
     the categories, candy-cane stripes, the banner, falling snow, string lights. The ring (off,
     dim, solid, pulse) in the header, as the web TV draws it.
   - Checked live against a simulator hub: the Christmas look, a theme switch to classic and
     back, and the sounds each event triggers (from the app's log, `dev.buzzard.tv`/`sound`).
   - Not measured yet: CPU on an Apple TV HD with the snow (section 5's real-device test).
5. **Polish for a TV (built; real-TV measurements to do).**
   - BuzzardKit: `Latency` (WebSocket ping round trips, median and p95; the state has no hub
     timestamp, so this measures the connection) and `ReconnectPolicy` (offer the picker after
     3 failed tries; follow the same hub, by its Bonjour `id`, to a new address). HubConnection
     pings every 5 s.
   - The screensaver stays off while a game runs (started, not over).
   - Remote: Menu on the game asks before going back to the picker (straight back while
     disconnected); Play/Pause shows the hub address, connection state, round trips and states.
   - Reconnect banner over the last screen, which stays visible; "Press Menu to choose another
     hub" after 3 failed tries. A hub picked from the Bonjour list is followed to a new address.
   - Bold Text uses the heaviest Nunito; Increase Contrast darkens the stage and overlays and
     brightens the small text. VoiceOver announces each new clue.
   - Checked in the Simulator: the banner with the hub stopped and the reconnect when it came
     back, the details overlay, and the Menu confirm (the UI test now covers both).
   - **To do on the real TV:** play a game next to the Pi's own screen and film both at 240 fps
     (target: under 150 ms behind); note the Play/Pause round trips; check the snow's CPU, the
     Top Shelf image and the icon parallax.
   - **Read aloud (2026-12-19):** plays the hub's clue readings (`game.read`, prefetched from
     `audio.urls`) like the web TV: each `seq` once, never mid-clue after connecting, stops when
     `read` goes away, the sounds' volume and on/off. Speaker icon, reading countdown from
     `opens_at` (removed 2026-12-26), "BUZZ NOW!" when buzzing opens by itself. Checked against a simulator hub with
     the beep voice (`BUZZARD_TTS=beep`).
   - **Caught up with the web TV (2026-12-21):**
     - New Year's (`newyear`): gold categories with dark lettering, gold-framed tiles, gold
       streamers, and its sounds (party horns, fireworks, "Auld Lang Syne"). Confetti and corner
       fireworks come from `NewYearSky` (a function of the time, one Canvas at 30 fps) and are left
       out with Reduce Motion on. [Title](../img/appletv-newyear-title.jpg),
       [board](../img/appletv-newyear-board.jpg).
     - The ring counts down a reading in violet, in step with the bar. Removed 2026-12-26: the ring is
       dark while a clue is read, then all white when buzzing opens.
     - The catch-up handicap ("🐢 +200 ms") on the leader's score card, from `catch_up_ms`.
     - The nine seasonal themes (2026-12-22): `Palette.seasons`, `SeasonSky` (the hub's little pictures,
       `theme.bits`, drifting, with a burst on the Daily Double) and `SeasonSounds`. The line under
       the logo comes from the hub (`theme.banner`), so a birthday shows the name.
     - Checked in the Simulator against a local simulator hub. **To do on the real TV:** the
       confetti's CPU, and how the New Year's sounds come across.
6. **Distribution: TestFlight** since Jason joined the paid program (2026-12-26): `appletv/testflight.sh`,
   [how](../../appletv/BuzzardHost/README.md#testflight-paid-membership). Before that, a free Apple ID: installed from Xcode onto the
   Apple TV; a free account's install expires after 7 days, so reinstall weekly
   ([README](../../appletv/BuzzardTV/README.md#install-on-an-apple-tv)). The App Store still
   needs a demo mode for Apple's reviewers and a privacy note (local network only, no data collected).

## Quiz ladder screens (2026-12-22)

The app also shows the [quiz ladder](quiz-ladder.md): `BuzzardKit/Ladder.swift` (the state, `LadderQuestion` with
what may be on screen, the sounds) and `LadderView.swift` (question, money ladder, lifeline menu, the end), plus
the hot seat on the title screen. `LadderQuestion` marks the right answer only once the phase is `result`, and
tests prove it on fixtures 15–26. Still to do: look at it on a real Apple TV.

## What's needed from Jason

- A Mac with Xcode 16 or later, the Apple TV on the same network, and the Apple ID to sign with
  (for section 2 onward). Everything before that runs in CI.
- Done 2026-12-26: joined the paid Apple Developer Program, for TestFlight.

## Risks

- **Local network permission:** tvOS asks the first time the app looks for the hub. The app's
  Info.plist needs `NSLocalNetworkUsageDescription` and `NSBonjourServices` (`_buzzard._tcp`).
- **Plain http on the LAN:** connecting to `http://192.168.x.x` needs an App Transport Security
  exception. Hubs with HTTPS (`s1.buzzard.example.com`) don't; prefer the `https` TXT record.
- **Latency over Wi-Fi:** expected under 100 ms for a state message. Section 5 measures it.
- **Mac-only build:** the app can only be built on macOS (CI's macOS runner, or Jason's Mac). The
  hub side keeps working on Linux.
