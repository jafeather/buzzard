# Notes for AI agents and contributors

Buzzard: a family game-show buzzer system (Raspberry Pi 4 hub, 4 colored remotes + host button,
TV board, phone host page). Start with `README.md`, `docs/v1-spec.md` and `software/README.md`.

## Rules

1. **Keep the MCP complete.** Every feature a person can use (actions, settings, game types, library
   operations) must also be available through the MCP server (`software/buzzard/mcp_server.py`), and
   `docs/mcp.md` must describe it. Route new actions through `Hub.do()` and list them in `ACTIONS` +
   `ACTION_COVERAGE`; `software/tests/test_mcp.py` enforces this.
2. **One input path.** Simulated and real (GPIO) button presses both go through `Hub.handle_press(button, ts)`
   with a monotonic-nanosecond timestamp. Never decide the winner by arrival order.
3. **Game rules are pure.** `engine.py` and game modules do no I/O, so they can be unit-tested.
4. **No secrets in this public repo.** Wi-Fi passwords, Tailscale keys and tokens live in
   `secrets.json` on the Pi only.
5. Run `pytest` in `software/` before pushing. Keep `docs/` in step with behavior.
