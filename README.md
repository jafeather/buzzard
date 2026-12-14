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
| AI question authoring | JSON game format + import page; MCP server on the Pi later |

## Folder layout

```
README.md              this file
docs/
  v1-spec.md           v1 features, AI interface, 10-foot UI, buzzing rules, stack
  mcp.md               connect an AI assistant (Claude, Copilot, ChatGPT): setup, tools, game format
  deploy.md            Raspberry Pi: wiring diagram, first install, what runs at boot, updates
  game-ideas.md        other buzzer games to add after Jeopardy
  wiring.md            GPIO map, connector pinout, power, perfboard
  bom.md               parts list
  research.md          existing projects / products reviewed and what we borrowed
  open-items.md        decisions still to make, next steps
hardware/case/
  buzzer_hub_case.scad editable OpenSCAD source (all dimensions are parameters at top)
  case_base.stl        print as-is
  case_lid.stl         print plate-down
  case_lens.stl        print flange-down in white/natural filament
  *.png                renders
software/              (to come) Pi app, GPIO service, game format, MCP server
```

## Status

- Case v4 designed (Pi 4, 5x GX12, 16-LED ring). Not yet test-printed.
- GX12-2 connectors ordered.
- v1 software spec written (`docs/v1-spec.md`); code not started.

## License

MIT. Free for anyone to use, change and share, including the hardware files and docs. See [LICENSE](LICENSE).
