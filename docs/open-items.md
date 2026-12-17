# Open items / next steps

## Hardware
- [ ] Measure the 16-LED ring (OD / ID); confirm the 5×7 perfboard hole spacing (assumed 46 × 66 mm).
- [x] Base and lid printed; Pi and perfboard fit (lid reprint pending for the mirrored screw holes).
- [x] Power: the Pi's own USB-C 5.1 V 3 A supply. Shutdown button: a spare 16 mm buzzer-handle button.
- [ ] Decide remote cable length; add an inline GX12 pair mid-cable as a breakaway?

## Software (Pi)
See `v1-spec.md` for the full v1 feature list.
- [x] Provisioning per `deploy.md`: `bootstrap.sh`, Ansible `site.yml`, systemd units (app, kiosk, hotspot, updater, backup), CI workflow
- [x] Hardware drivers: `gpio.py` (libgpiod, kernel timestamps), `ring.py` (SPI), `lights.py` effects, `/diag` page + MCP tools
- [x] Buzzer service: timestamped edges, host lockout, early-buzz penalty, handicap field
- [x] Lid ring driver (SPI), player colors
- [ ] First install on the real Pi: check HDMI sound, kiosk, ring colors, button order (`deploy.md` checklist)
- [x] Add a Wi-Fi network from the host page (polkit rule lets the app use NetworkManager) + MCP tools
- [ ] SQLite schema: games, clues, players, results
- [ ] TV board + 10-foot menus (CEC remote), host phone page, web editor
- [x] MCP server with TV-shown PIN (`docs/mcp.md`); REST/OpenAPI for non-MCP clients still to do
- [ ] Scoreboard history
- [ ] After v1: Quick Draw, Stop When It's Right, Family Feud style (see `game-ideas.md`)
- [ ] Phone web app: player setup (names, check-in by button press), host controls

## Decided (2026-12-13)
- Name: **Buzzard** (repo `buzzard`, hostname `buzzard`)
- Wi-Fi: first network set in Raspberry Pi Imager; others added on the host page (incl. from the hotspot); no network names in the repo (2026-12-16)
- Tailscale: interactive login by QR code / link during install, no auth key (2026-12-16)
- AI PIN: new every boot
- Tailscale Funnel: off for now
- Player names and colors: assigned at game start via the phone web app ("press your button" check-in)
- Sound: HDMI audio through the TV
- Remote colors fixed: red, green, blue, yellow; hub sockets labeled H R G B Y
- License: MIT
- Daily Doubles + Final Jeopardy: yes (wagers entered on the host phone)
- Wrong answers cost points (no kid mode)
- Buzz-in timer: on (default 5 s), adjustable on the host phone; answer timer: none
- Next clue picker: last correct player, shown on the TV; host still taps it
- Early-buzz 0.25 s lockout: keep
- Handicap: manual sliders on the host phone, saved per player
- Storage: games as JSON files; players and results in SQLite
- All-time scoreboard: wins + best score (+ games), per game type
- Host page / AI answer visibility: open on the home network for now
- Game creation: import box on the host page; AI via MCP only (no REST API for now)
- TV-remote (HDMI-CEC) control: v1.1
- Other game types: not until Jeopardy is solid
- Sound effects: original, synthesized in the browser
- Frontend: plain HTML/JS, polished

## Future
- Pi HAT PCB to replace the perfboard: concept v0.3 in `hardware/hat/` (all through-hole, 30 mm CPU fan, DRC clean; not ordered or tested)
- Optional AI voice that reads clues aloud (local text-to-speech on the Pi, or a cloud voice); Whisper-style speech recognition to check spoken answers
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
- **TV sound on by default, controlled from the host page.** The TV shows "Click for sound", but
  there's no mouse on the TV, so nobody can click it. Make sound start on its own on the TV (the kiosk
  browser is allowed to autoplay), drop the button there, and put sound on/off and volume on the host
  page. Also hide the mouse pointer on the TV screen.
- **LED ring red looks orange/pink.** WS2812 5 V pixels: the red channel is the brightest and
  colours shift with the 50 % brightness cap. Calibrate per-channel colour (e.g. a colour-correction
  table / gamma per channel), maybe a "ring colours" test page to tune each player colour by eye, and
  check the 3.3 V data line isn't causing errors (the diode or level-shifter fallbacks).
- **Fix a judgement after the fact.** If the host taps the wrong button (e.g. *Wrong* instead of
  *Correct*), they can reopen that clue's result, pick who answered and whether it was right, and the
  scores are corrected (undo the old amount, apply the new). Should work for the last clue and any
  earlier one on the board, Daily Doubles (with the wager) and Final; logged in the game's history and
  available as an MCP action too. Until then: the host page's score adjust fixes the totals by hand.
- **Make AI-made games effortless for local and cloud agents.** Today: MCP on the home network with
  the TV's PIN, plus the host page's import box. To work out:
  - *Local agents*: **done (2026-12-16)**: Connect page (`/connect`) with a QR code + code on the TV,
    per-assistant keys that survive restarts, ready-made setup for Claude Code / Desktop, VS Code,
    Cursor and others, connection test, and an AI assistants list on the host page. Still open: a
    packaged Claude desktop extension (one-click install without Node.js).
  - *Cloud agents* (claude.ai, ChatGPT, phone apps) can't reach a home network. Options: a small cloud
    "inbox" each hub pairs with (code shown on the TV) that agents post games to and the Pi pulls from,
    with no inbound ports; import a game from a shared link or file; a public MCP endpoint on the relay.
  - A published game-writing guide in the repo (format, examples, difficulty by age, a ready-made
    prompt / Claude skill / custom GPT) so any agent writes valid games first time.
  - Review before saving: preview on the host page, validation messages an agent can fix, de-duplicate
    clues across saved games, ages and difficulty as game settings.

## Bugs
- [ ] Shutdown button (GPIO3) does nothing when pressed. Overlay is loaded (`soc:shutdown_button@3`
      exists); next: `pinctrl get 3` while held, logind journal, `systemd-inhibit --list`.

## Decisions pending
(none)
