![Buzzard: a family game-show buzzer system](docs/img/banner.jpg)

# Buzzard

A family game-show buzzer system (Jeopardy-style first, more games later). Hostname: `buzzard.local`.

A home game-show system: 4 player buttons + 1 host button plugged into a Raspberry Pi 4 hub.
The Pi decides who buzzed first, lights a 16-LED ring on the hub lid, drives the TV over
HDMI with the game board, and serves web pages for the host and for importing AI-written games.

## Current design (decisions so far)

| Area | Decision |
|---|---|
| Brains | Raspberry Pi 4 only (ESP32 dropped) |
| Display | Pi HDMI → TV, Chromium in kiosk mode |
| Player buttons | Adafruit 3D-printed button cases, unlit, 2 wires each |
| Connectors | GX12 2-pin panel sockets (4 players + host "H") |
| Winner light | 16-LED WS2812 (5050) ring under a printed lens in the hub lid |
| Power | The Pi's own USB-C supply (5.1 V 3 A); the ring runs off the Pi's 5V pin |
| Fairness | Kernel-timestamped GPIO edge events (libgpiod), earliest timestamp wins |
| AI question authoring | JSON game format + import page; MCP server on the hub (local AIs) and a Cloudflare relay for cloud AIs |

## Folder layout

```
README.md              this file
docs/
  v1-spec.md           v1 features, AI interface, 10-foot UI, buzzing rules, stack
  mcp.md               connect an AI assistant (Claude, Copilot, ChatGPT): setup, tools, game format
  themes.md            seasonal looks (holidays, seasons, birthdays) and how to add one
  read-aloud.md        the TV reads clues aloud (Piper voice on the Pi): using it, voices, how it works
  game-writing.md      how to write a good game (ages, difficulty, sources) + a prompt for any AI
  make-a-game.md       the hub writes a game itself with your ChatGPT plan or a Claude/OpenAI key: setup, privacy, limits
  cloud.md             cloud assistants (claude.ai, Claude app, ChatGPT) through the relay: setup, linking
  cloud-relay.md       how the relay works: architecture, security, decisions
  deploy.md            Raspberry Pi: wiring diagram, first install, what runs at boot, updates
  game-ideas.md        other buzzer games to add after Jeopardy
  wiring.md            GPIO map, connector pinout, power, perfboard
  bom.md               parts list
  research.md          existing projects / products reviewed and what we borrowed
  open-items.md        decisions still to make, next steps
hardware/case/
  README.md            print settings, screws and heat-set inserts, assembly order
hardware/hat/          concept PCB: Pi HAT for the buttons + ring (KiCad, Gerbers, renders); not for this build
  buzzer_hub_case.scad editable OpenSCAD source (all dimensions are parameters at top)
  case_base.stl        print as-is
  case_lid.stl         print plate-down
  case_lens.stl        print flange-down in white/natural filament
  *.png                renders
software/              the app: game engine, web pages (TV, host, /diag), MCP server, buttons, LED ring
appletv/               the Apple apps: the TV app, and the host app for iPhone and iPad (BuzzardHost)
software/tts/          the voice service that reads clues aloud (Piper; GPL-3.0, its own program and LICENSE)
provision/voice/       optional: run it on a faster computer for all hubs (docs/read-aloud.md)
skills/                Claude skill: buzzard-game-writer (writes and saves games)
cloud/relay/           Cloudflare Worker that lets cloud AI assistants reach hubs (OAuth, hub connections)
provision/             Raspberry Pi setup: README.md (step-by-step from Pi Imager), bootstrap.sh, site.yml, systemd units, update.sh
.github/workflows/     CI: tests, then promote main to the deploy branch the Pi pulls
```

## Status

- Case printed; Pi and perfboard fit. Lid fixed for reprint (screw holes were mirrored).
- Software: Jeopardy with Daily Doubles and Final, TV + host phone pages, MCP for AI assistants,
  clues read aloud on the TV (`docs/read-aloud.md`), simulator mode (`python -m buzzard`).
- Hardware drivers (buttons, LED ring), `/diag` page and Pi provisioning written; first install on
  the real Pi still to do (`docs/deploy.md`).

## License

MIT. Free for anyone to use, change and share, including the hardware files and docs. See [LICENSE](LICENSE).
The one exception is `software/tts/`, the voice service, which uses Piper and is GPL-3.0
([software/tts/LICENSE](software/tts/LICENSE)); the app only talks to it over a socket.
