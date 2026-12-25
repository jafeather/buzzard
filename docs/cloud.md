# Cloud AI assistants (claude.ai, the Claude app, ChatGPT)

Cloud assistants run in their companies' clouds and can't reach your home network. Buzzard reaches
them through a small **relay** that runs on your Cloudflare account. Each hub keeps one outgoing
connection to the relay, so nothing at home is opened to the internet. How it works and why:
[cloud-relay.md](cloud-relay.md).

```
claude.ai / ChatGPT ──HTTPS + sign-in──▶ relay (Cloudflare Worker) ◀──outbound WebSocket── hub
```

What a cloud assistant can do: **write games, save them, and see the game list, history and
scores.** Games it saves show up on the host page with ✨ and "by <name> (cloud)". It can also run a
game (host actions, scores) only after you allow that on the settings page. Wi-Fi, settings, deleting
games and diagnostics never work from the cloud. The hub enforces all of this, not the relay.

---

## 1. Set up the relay (once, for all your hubs)

The relay deploys from GitHub Actions whenever `cloud/relay` changes on `main`. It needs four
repository secrets (GitHub → the repo → **Settings → Secrets and variables → Actions → New
repository secret**):

| Secret | What |
|---|---|
| `CLOUDFLARE_API_TOKEN` | Cloudflare → **My Profile → API Tokens → Create Token → "Edit Cloudflare Workers"** template. Account resources: your account. Zone resources: the zone the relay lives on (for example `example.com`). |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare dashboard → **Workers & Pages** → Account ID (right-hand side) |
| `RELAY_HOST` | The relay's name, for example `relay.buzzard.example.com`. Cloudflare creates the DNS record and certificate. |
| `RELAY_ENROLL_TOKEN` | A long random string that lets *your* hubs register. Make one with `openssl rand -base64 33`. Keep it: each hub needs it too. |

With the `gh` CLI on a Mac, from the repo:

```bash
gh secret set CLOUDFLARE_API_TOKEN          # paste the token
gh secret set CLOUDFLARE_ACCOUNT_ID         # paste the account id
gh secret set RELAY_HOST --body relay.buzzard.example.com
openssl rand -base64 33 | tee /dev/tty | gh secret set RELAY_ENROLL_TOKEN   # note the value shown
gh workflow run CI --ref main               # deploy now
```

Check that `https://relay.buzzard.example.com/health` answers `{"ok":true,...}`.

Optional: three more secrets (`METRICS_URL`, `METRICS_ACCESS_CLIENT_ID`,
`METRICS_ACCESS_CLIENT_SECRET`) make the relay forward each hub's health stats to a dashboard you
run. See [fleet-metrics.md](fleet-metrics.md).

This uses Cloudflare's free tier: one Worker, two Durable Objects (one per hub plus one for link
codes) and one KV namespace (OAuth grants, stored hashed or encrypted). The deploy script creates
them. You can also deploy by hand: `cd cloud/relay && npm ci`, set the same four values as
environment variables, then `npm run deploy`.

## 2. Point each hub at the relay

Over SSH on the Pi:

```bash
sudo sh -c 'umask 077 && jq ".cloud_relay_url = \"https://relay.buzzard.example.com\" | .cloud_enroll_token = \"PASTE-ENROLL-TOKEN\"" /etc/buzzard/secrets.json > /etc/buzzard/secrets.json.new && mv /etc/buzzard/secrets.json.new /etc/buzzard/secrets.json'
sudo ansible-playbook -i localhost, -c local /opt/buzzard/app/provision/site.yml
```

A new hub asks for both during `bootstrap.sh`. The playbook writes `/etc/buzzard/cloud.json`
(readable by the app only) and restarts the app. On first contact the hub makes its own key pair;
the private key never leaves the Pi. The relay records the hub's public key, and from then on only
that key works for that hub. The enrollment token has then done its job: the hub stops sending it, and the
next setup run (a hub update that changes the setup, or the command above) leaves it out of `cloud.json`. It stays in
`/etc/buzzard/secrets.json`, which only root can read. To take it off a hub you give away:

```bash
sudo sh -c 'umask 077 && jq "del(.cloud_enroll_token)" /etc/buzzard/secrets.json > /etc/buzzard/secrets.json.new && mv /etc/buzzard/secrets.json.new /etc/buzzard/secrets.json'
```

Note the token somewhere safe first: GitHub never shows a saved secret again, and the next hub needs it.

The settings page then shows a **Cloud AI** section, and `/diag` shows
*Cloud AI: connected*.

## 3. Connect an assistant

**The easy way:** open the hub's **/connect** page (the TV's *Connect an AI* QR code, or the host
page's **Connect Claude, ChatGPT, Grok…** button) and pick your app. It gets a link code
automatically, opens Claude with Buzzard already filled in (a prefilled *Add custom connector*
link), gives the exact steps for ChatGPT, Grok and other apps, and says **Connected** as soon as
the app signs in. Microsoft Copilot (the consumer app) can't add custom tools; the page says so and
offers alternatives. The steps below do the same by hand.

On the hub's settings page (host page → **Settings**), under **Cloud AI**, copy the address (`https://relay…/mcp`) and tap **Link an
assistant (get a code)**. The code works once, for 10 minutes.

**Claude (web, desktop, phone app):** claude.ai → **Customize → Connectors → Add custom
connector**. Paste the address, add it, then **Connect**. A Buzzard page opens. Type the code,
optionally rename the connection (for example "Mom's Claude"), then **Connect**. Connectors added on
the web also show up in the Claude phone and desktop apps.

**ChatGPT** (on the web): open **chatgpt.com/plugins**, press **+**, then **Add custom MCP
server**. On the older layout it's **Settings → Apps → Advanced settings → Developer mode**, then
**Create app**. Paste the address, choose **OAuth** with the client ID and secret left empty, accept
the warning, and **Create**. Then sign in with a code the same way. In a chat, turn on Buzzard from
the **+** menu. ChatGPT asks before each tool that changes something; reading tools are marked
read-only, so they don't ask. Which plans can add custom servers, and use tools that save, is set
by OpenAI and your workspace admin.
The hub's setup page (`/connect`) shows these steps with the address filled in and a **Get a link
code** button.

**Never paste the address or the code into a chat.** The assistant then tries to reach the relay
from its own sandbox, which can't, and reports an error such as `ENOTFOUND`. The address goes in
the app's connector settings, and the code goes on the sign-in page that opens.

**Other MCP clients** that support remote servers with OAuth work the same way.

Then ask, for example: *"Make a Buzzard game for ages 8–12 about volcanoes, space and dogs, and
save it."* It shows up in the host page's game list.

### Several Buzzards (home, grandma's…)

One assistant can reach several hubs. Give each hub a name on its settings page (**Cloud AI → This
hub's name**, e.g. "Grandma's"). Get a code on each settings page and type them all on the sign-in page
(**More than one Buzzard? Add their codes**). The assistant then gets a `choose_hub` tool: "switch to
grandma's" and everything else goes to that hub. Already linked to one hub? Disconnect and connect
again in the AI app, with codes for all of them.

### When a hub is off

A game saved while a hub is off or offline is **kept on the relay** (up to 20 games, 7 days) and saved
automatically when the hub reconnects. The assistant is told it's queued, not saved. Other requests
get a clear "the hub is offline" answer. The settings page shows how many games are waiting.

## Managing

- **Settings → Cloud AI:** linked assistants with when they were last used (and other hubs they
  reach), and **Remove**. A removed assistant stops working on this hub at once (the hub refuses it even before the relay's revocation
  spreads).
- **Allow cloud assistants:** On/Off for the whole hub.
- **They can also run a game:** off by default.
- Local assistants can manage this too, with the MCP tool `cloud_assistants` (status, list,
  link_code, remove). That tool never works from the cloud.

## Troubleshooting

| Symptom | Check |
|---|---|
| No Cloud AI section on the settings page | `/etc/buzzard/cloud.json` missing: section 2 |
| `/diag`: *offline: … 403 unknown hub* | Wrong or missing `cloud_enroll_token` on the hub (only needed for the first connection) |
| *key changed: enrollment token needed* | The hub was reinstalled (new key). With the enrollment token in `secrets.json`, run the setup command from section 2 and it registers again |
| *clock skew* | The Pi's clock is off (it signs each request with the time). `timedatectl` |
| The assistant says "The Buzzard hub is offline" | The hub is off or has no internet. The relay answers for it |
| The code isn't accepted | Codes work once and last 10 minutes. Get a new one. Too many wrong tries locks that address for 10 minutes |
| ChatGPT takes the code, then says it failed to connect | The relay or the hub predates MCP 2026-07-28 support (they must pass on the `Mcp-Method` and `Mcp-Name` headers). Update both: the relay redeploys from `main`, the hub with its usual update. Claude still works then because it falls back to the older handshake |
| Assistant says a tool "isn't available to cloud assistants" | By design. Turn on "They can also run a game" if that's what you want |

Relay logs: Cloudflare dashboard → Workers → `buzzard-relay` → Logs (metadata only, no game content).
