# BuzzardTV (the Apple TV app)

SwiftUI, tvOS 17. The drawing only: the state, screen rules, connection and discovery live in
[`../BuzzardKit`](../BuzzardKit), and the drawing code it shares with the iPhone and iPad
[host app](../BuzzardHost/README.md) in `../Shared` (the game's screens are in `../Shared/Game`). The plan is [docs/plans/apple-tv.md](../../docs/plans/apple-tv.md).

## Build

The Xcode project is generated from `project.yml` (and not committed):

```
brew install xcodegen
cd appletv/BuzzardTV && xcodegen && open BuzzardTV.xcodeproj
```

Run `xcodegen` again after adding files or changing `project.yml`.

- **Previews** load the real hub states in `appletv/Fixtures`: one per fixture next to each
  screen's view, plus "Every fixture" in `BuzzardTVApp.swift`.
- **Without a hub:** run with the launch argument `-fixture 03-board` (Debug builds, Simulator).
  `-connect http://localhost:8765` goes straight to a hub without the picker.
- **The intro:** drawn and timed in BuzzardKit (`Intro.swift`, music in `IntroSound.swift`), shown by
  `../Shared/IntroView.swift`, with pictures from `../Art/make_intro.py`. Debug builds leave it out with `-fixture` or
  `-connect`; `-intro YES` or `-intro NO` decides either way.
- **UI test against a hub:** enters the address with the remote, waits for the game, presses
  Menu and checks the picker is back. Skipped unless an address is given:

  ```
  TEST_RUNNER_HUB_ADDRESS=https://buzzard.example.com xcodebuild test -project BuzzardTV.xcodeproj \
    -scheme BuzzardTV -destination 'platform=tvOS Simulator,name=Apple TV 4K (4th generation)'
  ```

  A local simulator hub works too: `cd software && BUZZARD_SIM=1 BUZZARD_PORT=8765 python -m buzzard`,
  then `http://localhost:8765`.

## Using it

- Each start opens with a 7-second intro like a 16-bit console's, while the app connects to the hub behind it. Any
  button skips it, and it ends at once if a game is on. It doesn't play with Reduce Motion on (Settings → Accessibility).
- First launch: the hubs Bonjour finds (`_buzzard._tcp`; the HTTPS name is used when the hub
  has one and answers there), or **Enter address**: `buzzard.local`, an IP (both http), or a full name (https).
- The choice is remembered. **Menu** on the game goes back to the picker (it asks first while
  connected). **Play/Pause** shows the hub address, connection state and round-trip times.

## Install on an Apple TV

1. Xcode → Settings → Accounts: add your Apple ID (a free one works; apps expire after 7 days).
2. Pair the Apple TV: on the TV, Settings → Remotes and Devices → Remote App and Devices; in
   Xcode, Window → Devices and Simulators.
3. In the project, BuzzardTV target → Signing & Capabilities: pick your team. A free account
   may need a unique bundle id (change `dev.buzzard.host` locally; don't commit your team).
4. Choose the Apple TV as the run destination and press Run.

**Reinstalling every 7 days** (free account), from the command line once the team is set up:

```
cd appletv/BuzzardTV && xcodegen
xcrun devicectl list devices                     # the Apple TV's identifier
xcodebuild -project BuzzardTV.xcodeproj -scheme BuzzardTV -destination "id=<device id>" \
  -derivedDataPath build -allowProvisioningUpdates DEVELOPMENT_TEAM=<your team id> build
xcrun devicectl device install app --device <device id> build/Build/Products/Debug-appletvos/Buzzard.app
```

The team id is in Xcode → Settings → Accounts (or the generated project after picking a team);
keep it out of `project.yml`.

## TestFlight (paid membership)

Both apps go up together with `../testflight.sh`: see the
[iPhone and iPad app](../BuzzardHost/README.md#testflight-paid-membership). On the Apple TV, get the TestFlight app
from the App Store and sign in with the invited Apple Account.
