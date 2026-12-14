# Open items / next steps

## Hardware
- [ ] Measure the 16-LED ring (OD / ID) and the perfboard hole spacing; update `buzzer_hub_case.scad`, re-export.
- [ ] Test-print the base back wall section to check the GX12 fit (12.2 mm hole, 2.4 mm wall).
- [ ] Choose the 5V supply and the shutdown pushbutton.
- [ ] Decide remote cable length; add an inline GX12 pair mid-cable as a breakaway?

## Software (Pi)
See `v1-spec.md` for the full v1 feature list.
- [ ] Repo skeleton + `setup.sh` (Pi OS Lite, Tailscale, Wi-Fi profiles from `secrets.env`, kiosk)
- [ ] Buzzer service: timestamped edges, host lockout, early-buzz penalty, handicap field
- [ ] Lid ring driver (SPI), player colors
- [ ] SQLite schema: games, clues, players, results
- [ ] TV board + 10-foot menus (CEC remote), host phone page, web editor
- [x] MCP server with TV-shown PIN (`docs/mcp.md`); REST/OpenAPI for non-MCP clients still to do
- [ ] Scoreboard history
- [ ] After v1: Quick Draw, Stop When It's Right, Family Feud style (see `game-ideas.md`)
- [ ] Phone web app: player setup (names, check-in by button press), host controls

## Decided (2026-12-13)
- Name: **Buzzard** (repo `buzzard`, hostname `buzzard`)
- Wi-Fi order: Home WiFi → Upstairs → Garage → own hotspot (ad hoc setup)
- AI PIN: new every boot
- Tailscale Funnel: off for now
- Player names and colors: assigned at game start via the phone web app ("press your button" check-in)
- Sound: HDMI audio through the TV
- Remote colors fixed: red, green, blue, yellow; hub sockets labeled H R G B Y
- License: MIT

## Decisions pending
