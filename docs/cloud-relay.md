# Cloud AI assistants: design

Status: **built 2026-12-17** (`cloud/relay`, `software/buzzard/cloud.py`); setup and use: [cloud.md](cloud.md).
Since 2026-12-17 also: an offline queue for `save_game` (in the hub's Durable Object), and one assistant
linked to several hubs (link records in the Registry object; the relay adds one tool, `choose_hub`).

## The problem

Local assistants (Claude Code, Claude Desktop, Cursor…) already reach the hub's MCP server on the
home network (`docs/mcp.md`). Cloud assistants can't: claude.ai, the Claude phone app, ChatGPT and
similar call MCP servers **from their own cloud**, over the public internet, and they expect:

- a public **HTTPS** URL with the MCP *streamable HTTP* transport, and
- **OAuth 2.1** as in the MCP authorization spec (discovery, PKCE, dynamic registration or client
  metadata documents), or no auth at all. ChatGPT needs developer mode for custom MCP servers.

The hub sits on a home LAN behind NAT, often on a network we don't control (relatives' houses),
and must not be opened to the internet.

## Options considered

| Option | Verdict |
|---|---|
| Open a port / Tailscale Funnel / Cloudflare Tunnel straight to the Pi | ✗ Puts the Pi (and its LAN) on the internet; OAuth server on every Pi; per-site setup. Funnel stays off (decided). |
| A "game inbox" web form or shared-link import only | ✓ Simple, but agents can't read the format, see saved games or fix errors in one conversation. Keep as a fallback. |
| **Relay: a small public MCP server in the cloud; each hub keeps one outbound connection to it** | **✓ Chosen.** Nothing inbound to the Pi, one URL for everyone, OAuth handled once, works at any site the hub can reach the internet from. |

## Architecture

```mermaid
flowchart LR
  subgraph cloud["Cloud assistants"]
    CA["claude.ai / Claude app"]
    GPT["ChatGPT (developer mode)"]
  end
  subgraph cf["Cloudflare (relay.buzzard.example.com)"]
    W["Worker: OAuth 2.1 + MCP endpoint /mcp"]
    DO["Durable Object per hub: live socket + small queue"]
    KV[("OAuth grants (encrypted, hashed tokens)")]
  end
  subgraph home["Home network"]
    HUB["Buzzard hub (Pi): cloud.py client → same MCP tools as local, filtered for cloud"]
    TV["TV + host phone"]
  end
  CA -- "HTTPS + OAuth token" --> W
  GPT -- "HTTPS + OAuth token" --> W
  W --- KV
  W -- "forward JSON-RPC" --> DO
  HUB -- "outbound WebSocket (signed hello)" --> DO
  HUB --- TV
```

**The relay is a thin, authenticated pipe.** It doesn't know any tools. It forwards MCP JSON-RPC
messages to the hub's own MCP server and returns the answers. The hub stays the **single source of
truth** for tools, validation and game rules, so a new feature on the hub reaches cloud assistants
without changing the relay. The rule in `AGENTS.md` (every feature goes through MCP) covers the
cloud for free.

Parts:

1. **Relay** (`cloud/relay/`, TypeScript, Cloudflare Workers): runs on the free tier.
   - `@cloudflare/workers-oauth-provider` is the OAuth 2.1 authorization server. It handles
     discovery, dynamic client registration, client metadata documents and PKCE, and stores
     tokens hashed and grants encrypted. Claude's callback (`https://claude.ai/api/mcp/auth_callback`)
     and ChatGPT's callback are allowed.
   - `/mcp`: the streamable-HTTP MCP endpoint. It checks the token, looks up which hub the grant
     belongs to, and forwards the request to that hub's Durable Object.
   - **One Durable Object per hub** holds the hub's WebSocket, using hibernation so an idle
     connection costs nothing. It forwards requests, waits up to 25 s for the answer, and keeps a
     small queue for games sent while the hub is offline.
   - `/link`: the page an assistant's sign-in popup opens. It asks for the link code from your
     host page. There are no accounts and no passwords.
2. **Hub client** (`software/buzzard/cloud.py`): one outbound WebSocket to the relay with
   reconnect and backoff, started by the app when cloud is enabled. It passes incoming JSON-RPC to
   the existing MCP server with a `cloud` caller identity, and sends the answers back.
3. **Settings page**: a "Cloud AI" section to link a new assistant (shows a code), list linked ones
   with last use, remove one, and set what cloud assistants may do.

## Linking an assistant (no accounts)

The "account" is the hub. Linking proves you're in the room, the same way the TV PIN does for
local assistants.

```mermaid
sequenceDiagram
  participant U as You (phone)
  participant H as Hub settings page
  participant R as Relay
  participant C as claude.ai
  U->>C: Add custom connector: https://relay.buzzard.example.com/mcp
  C->>R: OAuth discovery, client registration, /authorize (PKCE)
  R-->>U: Link page: "Enter the code from your Buzzard settings page"
  U->>H: Settings → Cloud AI → "Link an assistant"
  H->>R: (over the hub's socket) new link code please
  R-->>H: ABCD-EFGH (10 min, single use)
  U->>R: types ABCD-EFGH, names it "Jason's Claude"
  R->>R: grant = {hub_id, name, scope}
  R-->>C: redirect with auth code → tokens
  C->>R: tools/list, tools/call … (forwarded to the hub)
```

- **Link code:** 8 characters from an unambiguous alphabet (about 40 bits). It's made by the relay,
  shown only on the settings page, valid for 10 minutes and once. Tries are limited (5 per 10 minutes
  per hub and per IP address). Typing it is the consent step.
- One assistant can be linked to several hubs (link again with another hub's code). The tools then
  take an optional `hub` argument, defaulting to the most recently used hub.
- **Remove** on the settings page revokes the grant on the relay right away, and the hub also refuses
  that grant id from then on.

## Security

| Threat | Mitigation |
|---|---|
| Someone online finds the relay URL | It does nothing without a grant, and grants only come from a link code shown on a settings page. |
| Link code guessed | About 40 bits, 10-minute lifetime, single use, tries limited per hub and per IP address. |
| Stolen OAuth token | Access tokens last 1 hour and refresh tokens rotate. A token only reaches the one hub it was linked to and only the cloud-allowed tools. Remove it from the settings page. |
| A malicious hub, or someone registering junk hubs | Each hub has its own **Ed25519 key** (made on the Pi; the private key never leaves it, file mode 600). A hub can only act as itself. Registering a hub needs the owner's **enrollment token** (in `secrets.json`, like the Cloudflare token), so strangers can't use your relay. |
| Relay compromised | The relay can only send MCP requests that the hub then filters. It can't reach your network, run code on the Pi, or see Wi-Fi or local AI keys. The hub validates every game exactly as it does for local assistants. |
| Prompt injection through game content | Games are data. The TV and host page escape all text (they already do). Games from the cloud are marked as such and never put on the TV automatically; whether they also need approval is ❓ below. |
| Too much data or too many requests | Game size limits on both sides (as today), per-grant limits (for example 60 calls per minute), and Cloudflare's own DDoS protection. |
| Privacy | The relay stores hub id, public key, grant names and hashed tokens, plus queued games for up to 7 days. It doesn't keep game content or logs of your games. No personal accounts. |

**What cloud assistants may do** is allowlisted **on the hub**, which has the final say, and also
on the relay:

- **Always:** planning, writing and filing games, and setting up players: `plan_game`,
  `get_game_format`, `list_games`, `get_game`, `save_game`, `star_game`, `archive_game`,
  `set_players`, `set_player_ages`, `set_player_avatar`, `get_status`, `get_history`, `list_actions`.
- **Off by default, with a host-page switch:** running a game (`host_action`, `adjust_score`,
  `fix_result`, `daily_double_wager`, `final_jeopardy`, `load_game`, `end_game`, `resume_game`, `use_lifeline`, `set_handicap`,
  `set_catch_up`).
  The hub's `CLOUD_TOOLS` and `CLOUD_HOST_TOOLS` (in `mcp_server.py`) are the source of truth.
- **Never from the cloud:** Wi-Fi, AI connections, diagnostics and ring tests, deleting games, and
  the simulator's `press_button`.

## Maintainability

- **One place for tools:** the hub. The relay is about 300 lines with no game logic.
- **Versioned protocol:** the hub's hello message says `{proto: 1, app_version}`. The relay
  supports the current and previous version.
- **Repo layout:** `cloud/relay/` holds `wrangler.toml` and `src/`, with tests in vitest using
  Cloudflare's Workers test pool (Miniflare). CI runs the tests on every push. A deploy job runs on
  `main` when `cloud/**` changes, using a Workers-only Cloudflare token kept in GitHub secrets.
  The domain lives in secrets, not in the repo.
- **Seeing what's going on:** `/diag` and `get_diagnostics` show relay connected/disconnected,
  last error and number of linked assistants. Workers logs keep only metadata (no game content).
- **Cost:** within Cloudflare's free tier for a family's use (Workers requests plus Durable
  Objects with hibernation).
- **Many sites later:** the same relay serves every hub. Each hub has its own key, linked
  assistants and queue. That also covers the item in the HTTPS notes about not storing a
  zone-wide Cloudflare token on every Pi: the relay could update each hub's DNS record, so the
  Pis would no longer need that token. That's a later step.

## Build plan

1. **Relay MVP** (OAuth + link page + forwarding + Durable Object), tested with Claude Code
   against a dev Worker.
2. **Hub client** (`cloud.py`, the `cloud` caller identity, allowlist, enrollment) plus a host
   page section to link, list and remove assistants. `/diag` and MCP status. Tests with a fake
   relay.
3. **Inbox:** games from the cloud wait for approval on the host page (preview the board,
   approve or reject), plus a notice on the TV.
4. **Docs:** how to add the connector in claude.ai, the Claude app and ChatGPT developer mode,
   with screenshots of the link page.
5. Later: the switch for running games from the cloud, and DNS updates through the relay.

## Decisions (2026-12-17)

- v1 scope: write, save and list games; running a game only when the host turns it on (settings page).
- No approval step: cloud-made games are saved straight away, marked ✨ "by <name> (cloud)" on the host
  page; nothing goes on the TV until someone picks it.
- Relay host name: kept out of the repo (GitHub secret `RELAY_HOST`).
- One enrollment token for all the owner's hubs (`RELAY_ENROLL_TOKEN`; `cloud_enroll_token` on each hub).
