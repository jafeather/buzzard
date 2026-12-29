# Buzzard for iPhone and iPad

SwiftUI, iOS 17, one app for both, called **Buzzard** on the Home Screen (`BuzzardHost` in the code). It does what the hub's web pages for the host do: run a game
(`/host`), change settings (`/settings`) and check the hardware (`/diag`). It can also show the game
itself, for [playing without a TV](#playing-without-a-tv).

It opens on two buttons and remembers the choice: **Buzzer game** (all of that) and **iPad only** (or iPhone
only), for [playing without a hub](#playing-without-a-hub). Either way leads back to the other: Settings → This
hub, the hub picker, or the bottom of the iPad-only list.

Each start opens with a short version of the [Apple TV app's intro](../BuzzardTV/README.md#using-it), under 3 seconds. A tap
skips it, it ends at once if a game is on, and its music stays quiet in Silent Mode. It doesn't play with Reduce Motion on.

| Tab | What's there |
| --- | --- |
| Play | The buttons for this moment, the clue and its answer, wagers, the final round, quiz ladder controls, the round and its host in a multi-round game, read-aloud, the board (tap a played clue to fix its result), players, the all-time table |
| Games | The library: play, preview with answers and sources, star, archive (played games show when, and when they go there by themselves), import JSON; make a new game with your own AI account, or a multi-round game from boards in the list |
| Settings | Game, players' ages, sound and voice, theme and birthdays, AI assistants (and the account that makes games: a ChatGPT plan, or a Claude or OpenAI key), Wi-Fi, diagnostics (buttons, ring, ring colors, cards, storage), feedback, this hub (restart and shut it down) |

An iPad shows the buttons and the board side by side, and the settings list next to the open page.

## Playing without a TV

**Show the game here** (an iPhone held sideways) on the Play tab turns the app into the game's screen, for
a few players on the couch. It draws the Apple TV app's screens (`../Shared/Game`) with its sounds and the
clues read aloud, and nobody has to host:

- Players tap their picture to join, the clue they want, and a quiz ladder's answers and lifelines. A bar
  at the bottom has what comes next.
- Buzzing in stays on the hub's buttons, so it's fair.
- Whoever buzzed in says their answer, then taps **Check the answer** and **Got it** or **Missed it**. After
  a miss the clue ends, because everyone has seen the answer. To let others try, have someone host from
  another phone: this screen follows along.
- Daily Double and final wagers are tapped in. For the final, pass the iPad around.
- In a [multi-round game](../../docs/hosting.md#multi-round-games-everyone-hosts-a-round) the title screen's bar also has who hosts
  the round, or **Nobody** (then all four can play), and **Next** goes on to the next round.
- The speaker button silences this device, for when a TV is on too.

What a tap does and what the bar offers is in BuzzardKit (`Couch.swift`), with tests. Taps go through the
same actions as the host's buttons.

## Playing without a hub

**iPad only** plays with no hub, buttons or Wi-Fi, for example on a plane. It uses the same screens; everything
is tapped. An iPhone has only the Quiz Ladder; an iPad has board games too.

- **Buzz pads:** in a board game each player has a pad in their color at the left or right edge. The pads light up
  when the clue has been read; the first touch wins (by the time the finger came down), and touching too early
  locks that pad for a quarter second. Then as on the couch: say the answer, **Check the answer**, **Got it** or
  **Missed it**. A player's delay (a head start for the others) is set next to their name.
- iPadOS has gestures for four and five fingers. If one of them ends the game's screen, turn them off in the
  Settings app: Multitasking & Gestures → Four & Five Finger Gestures.
- **Games:** the ones that come with Buzzard, and copies. In a Buzzer game, the Games tab has **Keep on
  this iPad** on every game: it copies the questions, the hub's recorded voice, and the players' names and
  pictures and delays. If the game changes on the hub, that turns into **Update the copy**. Swipe a copy left to remove it.
- **Reading aloud:** with the hub's recordings; without them, in the device's own voice (`DeviceVoice`).
- **Results** stay on this device, in a table of their own. So does which questions were shown.
- Not here: multi-round games, making new games, birthdays, the catch-up handicap, fixing a result afterwards.

`LadderRules` and `BoardRules` in BuzzardKit are Swift versions of the hub's `ladder.py`, and `jeopardy.py` with
`engine.py`. `software/tools/rule_recordings.py`
records whole games with the hub's rules in `../Recordings`, and BuzzardKit's tests replay them step by step, so
the two can't drift apart. **When you change those files, run that tool and change the Swift rules too** (pytest
fails until you do the first, BuzzardKit's tests until the second). `LocalHub` does what `hub.py` does around the
rules, and `LocalStore` keeps the files. Themes and games are the hub's own folders, put in the app as they are.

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
- Debug builds take `-connect http://localhost:8765` to skip the hub picker, and `-local test` to keep
  games and results for playing without a hub apart from the real ones (`-fresh YES` empties them first).
- `./run-ui-tests.sh` starts a hub in simulator mode with a stand-in for ChatGPT (`test_hub.py`),
  then hosts a board game and a quiz ladder, plays both without a host, plays one without the hub, makes a new game and opens every settings page on an iPhone and an iPad simulator. CI runs it on every pull request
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

`../testflight.sh` builds this app and the Apple TV app for release and uploads both. They share the bundle id
`dev.buzzard.host`, so App Store Connect has one app, Buzzard, with an iOS and a tvOS side.

Once:

1. Accept the agreements on https://developer.apple.com/account, and sign in to Xcode → Settings → Accounts with
   that Apple Account. The team id is under Membership details.
2. `BUZZARD_TEAM=<team id> ../testflight.sh --check` builds both without uploading, and registers the bundle id.
   Xcode may ask for a device first: connect the iPhone, and pair the Apple TV.
3. In App Store Connect → Apps → + → New App: platforms iOS and tvOS, the name, and the bundle id. A name has to
   be unique in the whole App Store; it can differ from the name under the icon.

For each version: `BUZZARD_TEAM=<team id> ../testflight.sh`. It sets the build number from the time, so there is
nothing to raise; change `MARKETING_VERSION` in both `project.yml` files for a new version number. Then in App Store
Connect → TestFlight, add testers. People on your App Store Connect team can test right away; anyone else needs
Apple's beta review first. A build expires after 90 days.

`../Shared/PrivacyInfo.xcprivacy` is the privacy manifest Apple requires, for both apps.

TestFlight can update an iPhone or iPad app that was installed from Xcode with the same team, and then its games,
results and pairing stay. The Apple TV app used to be `dev.buzzard.tv`, so there TestFlight adds a new app: delete the old one.
