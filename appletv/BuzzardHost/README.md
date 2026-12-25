# Buzzard Host (the iPhone and iPad app)

SwiftUI, iOS 17, one app for both. It does what the hub's web pages for the host do: run a game
(`/host`), change settings (`/settings`) and check the hardware (`/diag`). It can also show the game
itself, for [playing without a TV](#playing-without-a-tv).

| Tab | What's there |
| --- | --- |
| Play | The buttons for this moment, the clue and its answer, wagers, the final round, quiz ladder controls, read-aloud, the board (tap a played clue to fix its result), players, the all-time table |
| Games | The library: play, preview with answers and sources, star, archive (played games show when, and when they go there by themselves), import JSON; make a new game with your own AI account |
| Settings | Game, players' ages, sound and voice, theme and birthdays, AI assistants (and the account that makes games: a ChatGPT plan, or a Claude or OpenAI key), Wi-Fi, diagnostics (buttons, ring, ring colors, cards, storage), feedback, this hub |

An iPad shows the buttons and the board side by side, and the settings list next to the open page.

## Playing without a TV

**Play on this iPad** (or iPhone, held sideways) on the Play tab turns the app into the game's screen, for
a few players on the couch. It draws the Apple TV app's screens (`../Shared/Game`) with its sounds and the
clues read aloud, and nobody has to host:

- Players tap their picture to join, the clue they want, and a quiz ladder's answers and lifelines. A bar
  at the bottom has what comes next.
- Buzzing in stays on the hub's buttons, so it's fair.
- Whoever buzzed in says their answer, then taps **Check the answer** and **Got it** or **Missed it**. After
  a miss the clue ends, because everyone has seen the answer. To let others try, have someone host from
  another phone: this screen follows along.
- Daily Double and final wagers are tapped in. For the final, pass the iPad around.
- The speaker button silences this device, for when a TV is on too.

What a tap does and what the bar offers is in BuzzardKit (`Couch.swift`), with tests. Taps go through the
same actions as the host's buttons.

## How it talks to the hub

It uses the hub's existing WebSocket and REST API, so there is nothing to add to the hub or to its
MCP server for it. The hub checks every action; the app only decides which buttons make sense
right now, with the same rules as the web pages. Those rules, the requests and the state types are
in [`../BuzzardKit`](../BuzzardKit) (`HostScreen`, `LadderControls`, `ResultFix`, `HubAPI`,
`HostState`, `GameBrief`, `Diagnostics`) with tests. `../Shared` has the drawing code the Apple TV app also uses.

Signing in with ChatGPT is easier here than on the web page: ChatGPT sends the browser back to
`127.0.0.1` on the device itself, and the app listens there while the sign-in page is open
(`SignInCatcher`), so nobody has to copy that address. If the app misses it, it can still be pasted.

**When you change `host.html`, `make.html`, `settings.html`, `ladder-host.js` or `diag.html`, change this app too.**

Left to the web pages: the step-by-step Connect page for AI assistants (the app links to it), the
health stats details on `/diag`, and taking a new photo for a player (the app picks one from the
photo library).

## Build

The Xcode project is generated from `project.yml` (and not committed):

```
brew install xcodegen
cd appletv/BuzzardHost && xcodegen && open BuzzardHost.xcodeproj
```

- Previews use the hub states in `appletv/Fixtures`.
- Debug builds take `-connect http://localhost:8765` to skip the hub picker.
- `./run-ui-tests.sh` starts a hub in simulator mode with a stand-in for ChatGPT (`test_hub.py`),
  then hosts a board game and a quiz ladder, plays both without a host, makes a new game and opens every settings page on an iPhone and an iPad simulator. CI runs it on every pull request
  and keeps the screenshots (artifact `host-app-screenshots`).
- `HUB_ADDRESS=http://localhost:8765 swift test --filter LiveHubTests` in `../BuzzardKit` checks
  every request against a simulator hub, without the app.

## Install on your iPhone or iPad

1. Xcode → Settings → Accounts: add your Apple ID. A free one works, but the app stops opening
   after 7 days and has to be installed again. With a paid membership it lasts a year, and
   TestFlight works.
2. Connect the device with a cable, and turn on Settings → Privacy & Security → Developer Mode on it.
3. BuzzardHost target → Signing & Capabilities: pick your team. If the bundle id `dev.buzzard.host`
   is taken, use one of your own. Don't commit either.
4. Choose the device as the run destination and press Run.

On first launch iOS asks to let the app find devices on the local network. It needs that to reach
the hub. If it was refused: Settings → Privacy & Security → Local Network.

## TestFlight (paid membership)

In App Store Connect, create an app with the bundle id. Then in Xcode: Product → Archive →
Distribute App → TestFlight. Raise `CURRENT_PROJECT_VERSION` in `project.yml` for each upload. A
build expires after 90 days.
