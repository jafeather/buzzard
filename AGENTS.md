# Notes for AI agents and contributors

Buzzard: a family game-show buzzer system (Raspberry Pi 4 hub, 4 colored remotes + host button,
TV board, phone host page). Start with `README.md`, `docs/v1-spec.md` and `software/README.md`.

## Rules

1. **Keep the MCP complete.** Every feature a person can use (actions, settings, game types, library
   operations) must also be available through the MCP server (`software/buzzard/mcp_server.py`), and
   `docs/mcp.md` must describe it. Route new actions through `Hub.do()` and list them in `ACTIONS` +
   `ACTION_COVERAGE`; `software/tests/test_mcp.py` enforces this.
   One exception: playing on an iPad or iPhone without a hub (appletv/BuzzardHost, "Playing without a hub").
   MCP is the hub's, so assistants can't reach games, names and results kept on a device. What an
   assistant saves on the hub can be copied to the device in the app.
2. **One input path.** Simulated and real (GPIO) button presses both go through `Hub.handle_press(button, ts)`
   with a monotonic-nanosecond timestamp. Never decide the winner by arrival order.
3. **Game rules are pure.** `engine.py` and game modules do no I/O, so they can be unit-tested.
   The iPad app has its own copy of the rules for playing without a hub: after changing `ladder.py`,
   `jeopardy.py` or `engine.py`, run `python tools/rule_recordings.py ../appletv/Recordings` in `software/` and update `LadderRules.swift` or `BoardRules.swift` (appletv/BuzzardKit).
4. **No secrets in this public repo.** Wi-Fi passwords, Tailscale keys and tokens live in
   `secrets.json` on the Pi only.
5. Run `pytest` in `software/` before pushing. Keep `docs/` in step with behavior.
6. **Cloud assistants get an allowlist, decided on the hub.** Calls from claude.ai/ChatGPT arrive
   through the relay (`cloud/relay`, docs/cloud.md) and only reach the tools in `CLOUD_TOOLS`
   (plus `CLOUD_HOST_TOOLS` when the host allows it) in `mcp_server.py`. A new tool is local-only
   unless you add it there on purpose; never add network, Wi-Fi, admin or delete tools. The relay
   itself stays a thin pipe with no game logic.
