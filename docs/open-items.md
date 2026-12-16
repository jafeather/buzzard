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

## Decisions pending
(none)
