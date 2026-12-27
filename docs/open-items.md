# Open items / next steps

## Hardware
- [ ] Measure the 16-LED ring (OD / ID); confirm the 5×7 perfboard hole spacing (assumed 46 × 66 mm).
- [x] Base and lid printed; Pi and perfboard fit; lid reprinted with the screw-hole fix (2026-12-16).
- [x] Power: the Pi's own USB-C 5.1 V 3 A supply. Shutdown button: a spare 16 mm buzzer-handle button.
- [x] Remote cables ~6 ft, no breakaway plug (decided 2026-12-17)

## Software (Pi)
See `v1-spec.md` for the full v1 feature list.
- [x] Provisioning per `deploy.md`: `bootstrap.sh`, Ansible `site.yml`, systemd units (app, kiosk, hotspot, updater, backup), CI workflow
- [x] Hardware drivers: `gpio.py` (libgpiod, kernel timestamps), `ring.py` (SPI), `lights.py` effects, `/diag` page + MCP tools
- [x] Buzzer service: timestamped edges, host lockout, early-buzz penalty, handicap field
- [x] Lid ring driver (SPI), player colors
- [x] First install on the real Pi (2026-12-16): HDMI sound, kiosk, button order, ring colors checked
- [x] Add a Wi-Fi network from the settings page (polkit rule lets the app use NetworkManager) + MCP tools
- [x] Storage: games as JSON files (`storage.py`), players / results / avatars in SQLite (`history.py`)
- [x] TV board and host phone page
- [ ] TV remote control (HDMI-CEC) for 10-foot menus; a web game editor (today: AIs or JSON import)
- [x] MCP server (`docs/mcp.md`): local assistants by code, cloud assistants through the relay
- [ ] REST/OpenAPI docs for non-MCP clients
- [x] Scoreboard history (leaderboard on the TV and host page)
- [x] Player stats: `/stats` on the host's phone and on the TV (`player_stats.py`, every answer saved in the `answers` table).
  MCP `get_player_stats`, `show_player_stats`. Not in the iPhone, iPad and Apple TV apps yet
- [ ] After v1: Quick Draw, Stop When It's Right, Family Feud style (see `game-ideas.md`)
- [x] Phone host page: player names, pictures, host controls. Setup (game options, handicaps, sound, theme,
  AI, Wi-Fi, feedback) moved to its own settings page, `/settings` (2026-12-21)
- [x] Press your button to join (2026-12-17): title screen check-in, only checked-in players play
- [ ] Make a game with your own AI account (`make-a-game.md`): ChatGPT sign-in, Claude and OpenAI
  keys, the `/make` screen and the same in the iOS app are built; still to do: a real game with a Claude key

- [x] Playing on an iPad or iPhone without a hub (`appletv/BuzzardHost/README.md`): Quiz Ladder, and on an
  iPad board games with buzz pads (2026-12-25)

- [ ] System updates (`deploy.md` §5b). Built 2026-12-24: health check, **Update now** on the settings page (off unless the owner allows it), MCP `os_update`.
  Two copies of the system from first setup, and moving a hub to a new card (§5c, §5d), built 2026-12-24; not yet tried on a real Pi.
  Still to do: *Update now* updates the spare copy and tries it, *Go back* in settings and MCP, restart by itself when a
  new copy hangs while starting (`kernel_watchdog_timeout` in config.txt), failure tests on the real Pi, then a monthly
  update at about 4 AM (never at power-on)

## Decided (2026-12-13)
- Name: **Buzzard** (repo `buzzard`, hostname `buzzard`)
- Wi-Fi: first network set in Raspberry Pi Imager; others added on the settings page (incl. from the hotspot); no network names in the repo (2026-12-16)
- Setup hotspot: `BuzzardSetup` with the fixed password `buzzard1` on every hub, so a phone can set up Wi-Fi with no TV or cable (2026-12-24). The settings page opens by itself on a phone that joins; not yet tried with a real Pi and phones
- Tailscale: interactive login by QR code / link during install, no auth key (2026-12-16)
- AI PIN: new every boot
- Tailscale Funnel: off for now
- Player names and colors: assigned at game start via the phone web app ("press your button" check-in)
- Sound: HDMI audio through the TV
- Remote colors fixed: red, green, blue, yellow; hub sockets labeled H R G B Y
- License: MIT
- Daily Doubles + Final Jeopardy: yes (wagers entered on the host phone)
- Wrong answers cost points (no kid mode)
- Buzz-in timer: on (default 5 s), adjustable on the host phone; answer timer: none, except in the final
  (30 s by default, the length of the show's thinking music; 2026-12-26)
- Next clue picker: last correct player, shown on the TV; host still taps it
- Early-buzz 0.25 s lockout: keep
- Handicap: manual sliders on the host phone, saved per player
- Storage: games as JSON files; players and results in SQLite
- All-time scoreboard: wins + best score (+ games), per game type
- Host page / AI answer visibility: open on the home network for now
- Game creation: import box on the host page; AI via MCP only (no REST API for now)
- TV-remote (HDMI-CEC) control: v1.1
- Other game types: not until Jeopardy is solid (the first, the Quiz Ladder: 2026-12-22)
- Sound effects: original, synthesized in the browser
- Frontend: plain HTML/JS, polished

## Future
- Built-in battery: **hardware designed 2026-12-20, not built** (Waveshare UPS HAT (E) beside the Pi, HAT v0.4 battery input, case `battery = true`). Next: measure a real UPS (E), build, then the software (battery level on `/diag`/host page/MCP, low-battery shutdown). Long USB-C cable for now. See [plans/battery.md](plans/battery.md)
- NFC cards to start a game (a card per topic / age group / school subject): reader software **written 2026-12-22, not tried on a real reader** ([nfc.md](nfc.md): PN532 on the UART, HAT v0.5 J12): taps, saved cards, `/diag`, MCP `nfc_cards`. What a card does when tapped isn't decided
- Four-button host controller (A B C D) for a multiple-choice quiz game: **researched 2026-12-21, not built** (unlit red/blue/green/yellow 16 mm buttons, GX12-5 in the H hole, inputs on GPIO26/16/20/21; HAT v0.5). Case designed 2026-12-21 in `hardware/controller/`, not printed. See [plans/host-controller.md](plans/host-controller.md)
- Pi HAT PCB to replace the perfboard: concept v0.5 in `hardware/hat/` (all through-hole, 30 mm CPU fan, battery input, 5-pin controller socket, optional PN532 NFC header on the UART, spare-pins header (GPIO4/12/17), DRC clean; not ordered or tested)
- ~~Optional AI voice that reads clues aloud~~ (done 2026-12-19, [read-aloud.md](read-aloud.md)); Whisper-style speech recognition to check spoken answers
- **HTTPS with a real certificate (no Tailscale dependency).** **Done 2026-12-16** (`deploy.md` §6b): running on the first hub. As built:
  - Each hub gets a permanent random ID at setup and the name `<id>.buzzard.example.com`; random so public
    DNS records and certificate logs reveal nothing about where a hub is.
  - The Pi keeps that name's public DNS record pointed at its LAN IP itself (DNS provider API), so no
    local DNS entries are needed and it follows the hub between sites.
  - Its own Let's Encrypt certificate per Pi through the DNS-01 challenge (no ports opened), renewed
    automatically from 30 days before expiry; `/diag` warns if renewal fails. One certificate per Pi,
    not a shared wildcard, so one stolen Pi can't impersonate the others.
  - `.dev` is HTTPS-only in browsers (no plain-HTTP fallback), so keep `http://buzzard.local` and the IP
    as backup ways in. TV shows the address as text + QR code.
  - Announce `_buzzard._tcp` over Bonjour with the HTTPS name in the record, for future iOS / tvOS /
    Android apps to find the hub with no typing.
  - Decided: DNS on Cloudflare; one token per hub scoped to the zone (it can edit the whole zone).
    Later, for many sites: a small update service holding the one real token, so a stolen hub can
    only change its own record.
  - Watch for routers with DNS-rebinding protection (they block public names that point at private IPs).
- **TV sound on by default, controlled from the host page.** **Done 2026-12-16**: sound starts on its
  own on the TV (no click), on/off + volume on the host page (the TV chimes at the new volume), MCP
  `update_settings`; mouse pointer hidden on the TV.
- **LED ring red looks orange/pink.** **Done 2026-12-16** (needs a check on the real ring): gamma
  correction (default 2.6) removes the screen palette's small green/blue; the ring has its own player
  colours; tune by eye under *Ring colours* on `/diag` (or MCP `calibrate_ring`). If colours still
  glitch, check the 3.3 V data line (diode or level-shifter fallbacks in `wiring.md`).
- **Fix a judgement after the fact.** **Done 2026-12-16**: tap a used clue on the host board (or
  *Fix this result…* while the answer is up), set who answered and right/wrong; scores move by the
  difference, works for Daily Doubles (wager too) and Final results after the game; a finished game's
  leaderboard entry is re-saved. MCP `fix_result`.
- **Make AI-made games effortless for local and cloud agents.** Today: MCP on the home network with
  the TV's PIN, plus the host page's import box. To work out:
  - *Local agents*: **done (2026-12-16)**: Connect page (`/connect`) with a QR code + code on the TV,
    per-assistant keys that survive restarts, ready-made setup for Claude Code / Desktop, VS Code,
    Cursor and others, connection test, and an AI assistants list on the host page. Claude Desktop
    extension done 2026-12-17.
  - *Cloud agents*: **built 2026-12-17**: relay on Cloudflare (`cloud/relay`), hub client, host page section; setup in `cloud.md`. Offline queue and several hubs per assistant done 2026-12-17. Earlier notes: cloud agents (claude.ai, ChatGPT, phone apps) can't reach a home network. Options: a small cloud
    "inbox" each hub pairs with (code shown on the TV) that agents post games to and the Pi pulls from,
    with no inbound ports; import a game from a shared link or file; a public MCP endpoint on the relay.
  - Game-writing guide, MCP prompt and Claude skill: done 2026-12-17 (`game-writing.md`).
  - Review before saving: done 2026-12-17 (game preview on the host page, validation messages, repeated-clue
    warnings across saved games, `difficulty` + `audience`).

## Done 2026-12-17
- **Game library:** host page game list with Preview (every clue, answer and source), Play, star and
  Archive; archived games under "Show archived games" with Restore. MCP `archive_game`,
  `list_games(include_archived)`.
- **Fact-check references:** optional `sources` / `image` / `note` per clue and final; *Check answer*
  on the host page during a clue (with Wikipedia / web search fallbacks); AIs are asked to add real sources.
- **Player avatars:** tap the picture circle next to a player on the host page (camera or photo),
  saved with the player's name; shown on the TV score cards, buzz-in banner, game-over podium and
  leaderboard. Pictures are re-encoded on the hub (metadata such as GPS dropped).
- **Avatars through MCP:** `set_player_avatar` takes an SVG the AI draws, a base64 picture or an https
  link (the hub refuses links into the home network); works from cloud assistants too.

## Done 2026-12-17 (later)
- **Press your button to join** on the title screen: slots light up with name and picture, ring sweep
  and chime; only checked-in players play (nobody = everyone); host page In/Out; MCP `host_action join/leave`.
- **AI extras:** game-writing guide (`game-writing.md`) + MCP prompt `write_game` + Claude skill
  (`skills/buzzard-game-writer`) + a prompt for any AI; duplicate-clue warnings on save; `difficulty`;
  relay offline queue for `save_game`; one assistant across several hubs (`choose_hub`, hub names);
  one-click Claude Desktop extension (`buzzard.mcpb` from the Connect page).

## Done 2026-12-17 (evening)
- **Themes** (`themes.md`): `classic` + `christmas` (Dec 1–26, picked by date, or chosen on the host page /
  MCP). A theme is a folder with `theme.json` (date windows, CSS, effects module, pictures, ring idle).
  Ideas for more: Halloween, Valentine's, Fourth of July, birthdays (a one-day window).

## Future (added 2026-12-17)
- **More seasonal themes** (`themes.md` shows how): design each with its own stage, logo and mascot art,
  palette, effect and sounds, plus a ring pattern.
  - [x] *New Year's* (Dec 31 – Jan 1): **built 2026-12-20** as `newyear` ([themes.md](themes.md)):
    purple and gold with Jason's art (top-hat Buzzard, ribbon-and-fireworks stage), confetti and
    fireworks, a countdown sweep on the ring (`"idle": "countdown"`), party horns and "Auld Lang Syne".
    - [x] Apple TV app: the `newyear` palette, confetti and fireworks, and sounds (done 2026-12-21).
  - [x] **Built 2026-12-22** from the design agent's art: Valentine's, St. Patrick's, Fourth of July,
    Halloween, Thanksgiving, birthdays, winter, Easter and summer ([themes.md](themes.md)), on the hub
    and in the Apple TV app. The art brief and originals are in the project's files, not the repo.
- ~~**Fleet health dashboard**~~ Live 2026-12-18: hub heartbeats through the relay
  ([fleet-metrics.md](fleet-metrics.md)) into the owner's homelab dashboard. Simulator pilot, then
  the living-room Pi. New hubs: add the hub id to the `METRICS_HUBS` secret and redeploy the relay.

## Next (added 2026-12-18)

- [x] **Read clues aloud (Piper)**: built 2026-12-19, [read-aloud.md](read-aloud.md). Host page
  switch, Replay/Stop, voice speed, and buzzing that opens when the reading ends. Decided: GPL worker in `software/tts/` (own LICENSE), default voice
  `en_US-norman-medium` (male, public domain; was `ljspeech` until 2026-12-19, changed for a more
  game-show-host sound), normal speed by default (Slower on the host page).
  - [ ] On the Pi: listen to `norman` on the TV; if it's not right, pick `en_US-ryan-high` on the settings page
    and time it (`worker.py --bench`).
  - [x] Pick the voice on the settings page (built 2026-12-22): 11 US and British voices, downloaded on
    demand.
  - [ ] On the Pi: pick `en_GB-cori-high`, check it stays under the voice service's memory limit
    and time a game.
  - [x] Make the audio on a faster computer first (`buzzard-voice` on Tailscale), the Pi as backup (built 2026-12-26).
    - [ ] Set it up on the homelab, and check `/diag` on the hub.
  - [x] Apple TV app: play `game.read` (the state already carries it) and draw the `opens_at` countdown (done 2026-12-19; the countdown was removed 2026-12-26).
  - [x] No countdown to buzzing (2026-12-26): the LED ring (which counted down in violet since 2026-12-22) stays
    dark during the clue, then turns all white when buzzing opens, and the TV's reading bar is gone. A
    countdown let players time their press, and the real show has none.
- [ ] **Play without a host.** The TV reads the clue and the buzzers open when it finishes. After an
  answer the TV shows the response, and the other players press to challenge within 5 s (majority
  overrules; the host button, if held, overrides). A wrong answer doesn't reopen the clue (a setting
  could switch to Jeopardy's rule). Daily Double and Final wagers by buttons (tap to raise, hold to
  lock). Builds on read-aloud.
  - **Opening without a host:** the ring is dark while the clue is up, then turns white with
    "BUZZ NOW!" on the TV and the buzzers open. Reading time = the clue's audio length when read-aloud is on. Without audio it's
    estimated from the clue (about 0.35 s a word + 1.5 s, between 3 and 10 s), with a setting for
    slower readers. After an answer, a bar times the 5 s challenge window.
- [ ] **Answer by microphone (later).** Whisper (whisper.cpp) on the Pi with a USB conference mic.
  The buzz starts a 5 s recording, transcribed in about 1-3 s, then compared with the response and
  a new per-clue `accept` list the AI writes. When unsure, fall back to the challenge vote.
- [x] **NFC header on the HAT.** Done in v0.5 as J12, on the UART instead of I2C (the Pi 4's I2C
  clock-stretching bug). Avoid RC522 boards, which are SPI only and clash with the ring.
- [ ] **NFC cards: what they do** (the hub already recognises cards, [nfc.md](nfc.md)). Ideas: topic packs (tap to load a pre-made game); "make it now" cards (the hub asks an
  AI for a fresh game: needs the hub's own Anthropic API key, a few cents a game, about 30-60 s);
  player cards (tap to join with your name and picture). NTAG215 stickers, written from a phone or
  the host page.
- [ ] **Battery build.** About 4 W average without HDMI (Pi 4 about 3 W plus the ring); measure with
  a USB meter. A 10,000 mAh pack runs about 7-8 h, 2 x 18650 about 4-5 h. Needs pass-through
  charging that never drops out, a battery level the Pi can read (fuel gauge over I2C) for `/diag`
  and a low-battery shutdown, and ring brightness capped on battery.
- [ ] **Board on the TV without HDMI.** Don't stream video: the TV shows the board page and gets
  only game state from the Pi (buzz timing stays on the Pi, so lag can't make it unfair). Chromecast
  and Google TV via DashCast (pychromecast), with no app needed; Fire TV's Silk browser; Apple TV
  needs a native app: in progress, see [plans/apple-tv.md](plans/apple-tv.md) (sections 1–5 of 6 built; section 5's real-TV measurements and section 6 remain) and
  [plans/apple-tv-design.md](plans/apple-tv-design.md) (design for sections 3–6; art in `appletv/Art`).

## Later (hardware and software)

- [x] **Single-player multiple-choice game: built 2026-12-22 as the Quiz Ladder**
  ([plans/quiz-ladder.md](plans/quiz-ladder.md)), played with the four player buttons. Still open from the idea
  below: open answers, and the four-button controller. Not played on the real hub yet. The idea: one controller with four
  colored buttons (red, green, blue, yellow; maybe more). Each question shows four answers, one per
  color.
  - *Multiple choice* works with the buttons alone: press the color, no judging needed. It's a new
    game type (questions with four options and the right one marked), a money-ladder screen,
    lifelines (50:50: two wrong colors go dark; ask the audience, phone a friend), and walk-away.
  - *Open answer* (no options shown) needs the microphone (Whisper on the Pi) plus an LLM to judge
    the answer. **Strictness is configurable**, from loose to exact. Loose accepts "president
    Washington" for "George Washington"; exact needs the full name. The AI writing the game adds
    accepted answers and must-have parts per question, so most answers are judged without the LLM.
    The LLM decides close calls (needs an API key on the hub, as with the NFC "make it now" cards).
  - *Hardware*: a single 4-button controller on one GX12 port, or reuse the four player remotes. It
    builds on read-aloud (the question is read) and the microphone item above.

- [x] **Guided new-game setup** (2026-12-23): "I want to play a new Buzzard game" is enough; `plan_game`
  asks one question at a time ([mcp.md](mcp.md#guided-setup)).
  - [x] Players' ages are remembered (2026-12-24), so a regular crew only confirms. Settings page and `set_player_ages`.

- [x] **Played games go to the archive** (2026-12-24): marked as played when they end, archived 48 hours
  later unless starred ([mcp.md](mcp.md#played-games)). Archived games have a Play button too.
  - [x] The iPhone and iPad host app shows it too.

- [x] **Catch-up handicap (automatic, for mixed ages)** (2026-12-22): a player far ahead of second
  place gets a short buzzer delay that follows the lead. Rules in [v1-spec.md](v1-spec.md) §9; on
  the host page and MCP (`set_catch_up`), saved per game.
  - Decided for now: the TV shows it by the leader's score (🐢 +200 ms).
  - [x] Show it in the Apple TV app too (done 2026-12-21).

- [ ] **iPhone and iPad host app** ([appletv/BuzzardHost](../appletv/BuzzardHost/README.md)): running the
  game, the game library, settings and diagnostics. Built and tested in the simulators.
  - [ ] Try it on a real iPhone and iPad with the real hub.
  - [x] Playing on one shared iPad without a TV or a host (2026-12-24): the game's screens with taps, sounds
    and reading aloud; buzzing stays on the hub's buttons.
    - [ ] Hear and try it on a real iPad.
  - [ ] Phones as players (decided 2026-12-24: later). The hub would need to let phones join, and
    mixing Wi-Fi buzzing with the wired buttons needs a fairness fix.

## Longer term
- **TV apps instead of HDMI** (discussed 2026-12-17): the Pi stays on the network without a cable to
  the TV; a TV app draws the hub's live game state and plays the sounds. First step for any app: a
  display-pairing flow on the hub (the TV shows a code, the host approves it; today only the Pi's own
  browser is "the TV") and finding the hub on the network (Bonjour, or a typed code).
  - **Apple TV:** tvOS has no web views, so a native app (SwiftUI), or React Native tvOS if more
    platforms follow. Own TV: install from Xcode; TestFlight / App Store need the paid developer program.
  - **Samsung (Tizen):** the existing TV page packaged as a Tizen web app; own TV via developer mode.
    Store listing needs Samsung review (and a partnership for apps that load pages from a server).
  - Before building: try the Samsung's own browser at the hub's address, and AirPlay from an iPhone.

## Bugs
- [x] Shutdown button (GPIO3): works (confirmed 2026-12-17).

## Decisions pending
(none)
