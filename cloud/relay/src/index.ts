// Buzzard relay: the public MCP endpoint cloud AI assistants connect to.
//
//   claude.ai / ChatGPT --HTTPS+OAuth--> /mcp --(Durable Object per hub)--> hub's outbound WebSocket
//
// There are no accounts: linking an assistant means typing the one-time code shown on the hub's
// host page into this relay's sign-in page. The grant (and every token) is bound to that hub.
// The relay forwards MCP messages unchanged; the hub decides which tools a cloud assistant may use.
import {
  AuthorizationError, CimdFetchError, OAuthProvider,
  type ConsentDescription, type OAuthHelpers,
} from "@cloudflare/workers-oauth-provider";
import { HubObject, PROTO, type Link } from "./hub";
import { verifyHub } from "./hubauth";
import { Registry, type LinkRecord } from "./registry";

export { HubObject, Registry };

export interface Env {
  OAUTH_KV: KVNamespace;
  HUB: DurableObjectNamespace<HubObject>;
  REGISTRY: DurableObjectNamespace<Registry>;
  PUBLIC_URL: string;          // e.g. https://relay.buzzard.example.com (no trailing slash)
  ENROLL_TOKEN: string;        // Worker secret: lets the owner's hubs register
  // Health stats (docs/fleet-metrics.md): where to forward hub heartbeats. Unset = dropped.
  METRICS_URL?: string;
  METRICS_ACCESS_CLIENT_ID?: string;      // Cloudflare Access service token for that URL
  METRICS_ACCESS_CLIENT_SECRET?: string;
  METRICS_HUBS?: string;                  // hub ids allowed to send stats ("*" = all). Unset = none.
  METRICS_RETRY_MIN_MS?: string;          // first retry delay (tests shorten it)
  METRICS_REFILL_MS?: string;             // heartbeat rate: one per this many ms (tests shorten it)
  OAUTH_PROVIDER: OAuthHelpers;
}

// hubId is only in links made before one assistant could reach several hubs.
type Props = { linkId: string; name: string; hubId?: string };
const SCOPE = "buzzard";

// --- MCP endpoint (token already checked by the provider) ---------------------------------------
// MCP 2026-07-28 clients (ChatGPT) also send Mcp-Method, Mcp-Name and Mcp-Param-* headers, and
// servers reject a request whose headers are missing: pass them through.
const FORWARD_HEADERS = ["content-type", "accept", "mcp-protocol-version", "mcp-session-id", "mcp-method", "mcp-name"];
const FORWARD_PREFIX = "mcp-param-";

const registry = (env: Env) => env.REGISTRY.get(env.REGISTRY.idFromName("registry"));

// The one tool the relay adds itself: when an assistant is linked to several hubs, it says which
// hub the other tools talk to. Everything else is the hub's own MCP server.
const CHOOSE_HUB = {
  name: "choose_hub",
  description: "This assistant is linked to several Buzzard hubs (e.g. home and grandma's). Every other tool talks " +
    "to the current hub. Call with no arguments to list them; with hub (a name or id from the list) to switch.",
  inputSchema: { type: "object", properties: { hub: { type: "string", description: "hub name or id" } } },
};

function rpcResult(id: unknown, text: string, data: unknown, isError = false): Response {
  return Response.json({ jsonrpc: "2.0", id, result: { content: [{ type: "text", text }], structuredContent: data, isError } });
}

const mcpHandler = {
  async fetch(request: Request, env: Env, ctx: ExecutionContext<Props>): Promise<Response> {
    if (request.method !== "POST")
      // Stateless server: no server-sent event stream and no sessions to end.
      return new Response(null, { status: 405, headers: { Allow: "POST" } });
    const p = ctx.props;
    const reg = registry(env);
    let rec: LinkRecord | null = p.hubId
      ? await reg.adoptLegacy({ id: p.linkId, name: p.name, client: "", hubs: [{ id: p.hubId, label: "Buzzard" }], current: p.hubId, linked_at: Date.now() })
      : await reg.getLink(p.linkId);
    const body = await request.text();
    let msg: any = null;
    try { msg = JSON.parse(body); } catch { /* the hub answers bad JSON */ }
    if (!rec || !rec.hubs.length)
      return Response.json({ jsonrpc: "2.0", id: msg?.id ?? null, error: { code: -32001,
        message: "This assistant isn't linked to any Buzzard hub any more. Link it again with a code from the host page." } });

    if (msg?.method === "tools/call" && msg?.params?.name === "choose_hub") {
      const want = String(msg.params.arguments?.hub || "").trim().toLowerCase();
      if (want) {
        const hub = rec.hubs.find((h) => h.id === want || h.label.toLowerCase() === want)
          || rec.hubs.find((h) => h.label.toLowerCase().includes(want));
        if (!hub) return rpcResult(msg.id, `No linked hub called "${want}". Linked: ${rec.hubs.map((h) => h.label).join(", ")}`, { hubs: rec.hubs }, true);
        rec = (await reg.setCurrent(rec.id, hub.id)) || rec;
      }
      const cur = rec.hubs.find((h) => h.id === rec!.current) || rec.hubs[0];
      return rpcResult(msg.id, `Current hub: ${cur.label}. Linked hubs: ${rec.hubs.map((h) => h.label).join(", ")}.`,
        { current: cur, hubs: rec.hubs });
    }

    const current = rec.hubs.some((h) => h.id === rec!.current) ? rec.current : rec.hubs[0].id;
    const headers: Record<string, string> = {};
    for (const [k, v] of request.headers)
      if (FORWARD_HEADERS.includes(k) || k.startsWith(FORWARD_PREFIX)) headers[k] = v;
    const link: Link = { id: p.linkId, name: p.name };
    const r = await env.HUB.get(env.HUB.idFromName(current)).call(link, headers, body);

    if (msg?.method === "tools/list" && rec.hubs.length > 1 && r.status === 200) {
      try {
        const out = JSON.parse(r.body);
        if (out.result?.tools) {
          out.result.tools.push(CHOOSE_HUB);
          return Response.json(out, { headers: r.headers });
        }
      } catch { /* pass the hub's answer through */ }
    }
    return new Response(r.status === 202 ? null : r.body, { status: r.status, headers: r.headers });
  },
};

// --- pages and hub endpoints ----------------------------------------------------------------------
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

function page(title: string, body: string, status = 200, headers?: Headers): Response {
  const h = headers || new Headers();
  h.set("Content-Type", "text/html; charset=utf-8");
  h.set("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self' https: http://localhost:* http://127.0.0.1:*; frame-ancestors 'none'");
  h.set("X-Frame-Options", "DENY");
  h.set("Referrer-Policy", "no-referrer");
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>${esc(title)}</title>
<style>
 body{margin:0;font:16px/1.45 system-ui,sans-serif;background:#150528;color:#fff7e6;display:flex;justify-content:center}
 main{max-width:440px;width:100%;padding:28px 20px}
 h1{font-size:22px;margin:0 0 6px;color:#ffc93c} p{margin:8px 0}
 .card{background:#23033a;border:2px solid #0c0218;border-radius:14px;padding:16px;margin-top:14px}
 label{display:block;font-weight:700;margin:12px 0 4px}
 input{width:100%;box-sizing:border-box;font:inherit;font-size:20px;padding:10px;border-radius:10px;border:2px solid #3d1f5e;background:#0c0218;color:#fff7e6}
 #code{letter-spacing:.2em;text-transform:uppercase;font-weight:800}
 .btns{display:flex;gap:10px;margin-top:16px} button{flex:1;font:inherit;font-weight:800;padding:12px;border-radius:12px;border:2px solid #0c0218;cursor:pointer}
 .go{background:#ffc93c;color:#150528} .no{background:#3d1f5e;color:#fff7e6}
 .err{color:#ff7a6b;font-weight:700} .sub{color:#c9b8e8;font-size:14px} .warn{color:#ffc93c;font-weight:700}
</style></head><body><main>${body}</main></body></html>`, { status, headers: h });
}

function consentPage(d: ConsentDescription, handle: string, error = "", name = ""): string {
  const who = d.clientDomain ? `<strong>${esc(d.clientName)}</strong> (${esc(d.clientDomain)})` : `<strong>${esc(d.clientName)}</strong>`;
  return `<h1>Connect an AI to your Buzzard</h1>
<p>${who} wants to use your Buzzard hub: write and save games, see your games with their answers, scores and past results, and set players' names, ages and pictures. It can run a game only if the hub's settings page allows it.</p>
<p class="sub">Access goes to <strong>${esc(d.redirectHost)}</strong>.${d.redirectIsLoopback ? ` <span class="warn">That's an app on this computer; continue only if you just started connecting from it.</span>` : ""}</p>
<form method="post" class="card" autocomplete="off">
  <input type="hidden" name="handle" value="${esc(handle)}">
  <label for="code">Code from your host page</label>
  <input id="code" name="code" required autofocus inputmode="text" autocapitalize="characters" spellcheck="false" placeholder="ABCD-EFGH" maxlength="12">
  <p class="sub">On the host page: <b>Cloud AI → Link an assistant</b>. Codes work once, for 10 minutes.</p>
  <details><summary class="sub" style="cursor:pointer">More than one Buzzard (e.g. grandma's)? Add their codes</summary>
    <input name="code" inputmode="text" autocapitalize="characters" spellcheck="false" placeholder="second hub (optional)" maxlength="12" style="margin-top:8px">
    <input name="code" inputmode="text" autocapitalize="characters" spellcheck="false" placeholder="third hub (optional)" maxlength="12" style="margin-top:8px">
  </details>
  <label for="name">Name for this connection</label>
  <input id="name" name="name" maxlength="40" value="${esc(name || d.clientName)}">
  ${error ? `<p class="err">${esc(error)}</p>` : ""}
  <div class="btns"><button class="no" name="decision" value="deny" formnovalidate>Cancel</button>
    <button class="go" name="decision" value="approve">Connect</button></div>
</form>`;
}

async function authorize(request: Request, env: Env): Promise<Response> {
  const oauth = env.OAUTH_PROVIDER;
  try {
    if (request.method === "GET") {
      const req = await oauth.parseAuthRequest(request);
      const details = await oauth.describeConsent(req);
      const consent = await oauth.beginConsent(req);
      return page("Connect an AI to Buzzard", consentPage(details, consent.handle), 200, consent.headers);
    }
    if (request.method !== "POST") return new Response(null, { status: 405 });
    const form = await request.formData();
    const handle = String(form.get("handle") || "");
    if (form.get("decision") !== "approve") {
      const denied = await oauth.denyConsent(request, handle);
      return new Response(null, { status: 302, headers: denied.headers });
    }
    const name = String(form.get("name") || "").trim().slice(0, 40);
    const ip = request.headers.get("cf-connecting-ip") || "local";
    const r = await registry(env).redeem(form.getAll("code").map(String), ip);
    if (!r.hubs) {
      // Same page again (the consent handle is still unused): show what went wrong.
      const d = await oauth.describeConsent(await oauth.parseAuthRequest(new Request(request.url, { headers: request.headers })))
        .catch(() => null);
      const fallback = { clientId: "", clientName: "Your AI assistant", redirectUri: "", redirectHost: "", redirectIsLoopback: false, scope: [] };
      return page("Connect an AI to Buzzard", consentPage(d || fallback, handle, r.error, name), 400);
    }
    const approved = await oauth.approveConsent(request, handle, { scope: [SCOPE] });
    const client = await oauth.lookupClient(approved.request.clientId).catch(() => null);
    const linkId = crypto.randomUUID();
    const label = name || client?.clientName || "AI assistant";
    await registry(env).createLink({ id: linkId, name: label, client: client?.clientName || "", hubs: r.hubs,
      current: r.hubs[0].id, linked_at: Date.now() });
    const { redirectTo } = await oauth.completeAuthorization({
      request: approved.request,
      userId: `link-${linkId}`,
      scope: [SCOPE],
      metadata: { linkId, name: label, client: client?.clientName || "", linkedAt: Date.now() },
      props: { linkId, name: label } satisfies Props,
      revokeExistingGrants: false,
    });
    for (const h of r.hubs)
      await env.HUB.get(env.HUB.idFromName(h.id)).notify({ t: "linked", link: { id: linkId, name: label } });
    approved.headers.set("Location", redirectTo);
    return new Response(null, { status: 302, headers: approved.headers });
  } catch (e) {
    if (e instanceof AuthorizationError && e.redirectTo) return Response.redirect(e.redirectTo, 302);
    if (e instanceof AuthorizationError || e instanceof CimdFetchError) {
      const msg = e instanceof AuthorizationError ? e.description || "This sign-in link has expired." : "This app could not be verified.";
      return page("Buzzard", `<h1>Couldn't connect</h1><p>${esc(msg)}</p><p class="sub">Start connecting again from your AI app.</p>`, 400);
    }
    throw e;
  }
}

/** Requests from hubs, signed with their key (see hubauth.ts). */
async function hubEndpoint(request: Request, env: Env, path: string): Promise<Response> {
  const body = request.method === "GET" ? "" : await request.text();
  const auth = await verifyHub(request, env, body);
  if (!auth.ok) return Response.json({ error: auth.error }, { status: auth.status });
  const hub = env.HUB.get(env.HUB.idFromName(auth.hubId));
  if (path === "/hub/connect") {
    if (request.headers.get("upgrade")?.toLowerCase() !== "websocket")
      return Response.json({ error: "expected a WebSocket" }, { status: 426 });
    // The DO learns its hub id from the verified request (health stats are stamped with it).
    const fwd = new Request(request);
    fwd.headers.set("x-buzzard-verified-hub", auth.hubId);
    return hub.fetch(fwd);
  }
  if (path === "/hub/api/link-code" && request.method === "POST") {
    let label = "";
    try { label = String(JSON.parse(body || "{}").label || "").trim(); } catch { /* no label */ }
    const { code, expires } = await registry(env).createCode(auth.hubId, label);
    return Response.json({ code, expires, url: `${env.PUBLIC_URL}/mcp` });
  }
  if (path === "/hub/api/links" && request.method === "GET") {
    await adoptLegacyGrants(env, auth.hubId);
    const links = (await registry(env).linksForHub(auth.hubId)).map((l) => ({
      id: l.id, name: l.name, client: l.client, linked_at: l.linked_at,
      other_hubs: l.hubs.filter((h) => h.id !== auth.hubId).map((h) => h.label),
    }));
    return Response.json({ links, url: `${env.PUBLIC_URL}/mcp`, queued: await hub.queued() });
  }
  if (path === "/hub/api/revoke" && request.method === "POST") {
    let linkId = "";
    try { linkId = String(JSON.parse(body).link_id || ""); } catch { /* bad JSON */ }
    await adoptLegacyGrants(env, auth.hubId);
    const { found, remaining } = await registry(env).removeHub(linkId, auth.hubId);
    let revoked = 0;
    if (found && remaining === 0) revoked = await revokeLink(env, linkId, auth.hubId);
    return Response.json({ revoked: found ? Math.max(revoked, 1) : 0, still_linked_to_other_hubs: remaining });
  }
  if (path === "/hub/api/status" && request.method === "GET") {
    const st = (await hub.status()) as Record<string, unknown>;
    return Response.json({ hub: auth.hubId, proto: PROTO, ...st, queued: await hub.queued(),
      stats: await hub.statsStatus() });
  }
  return Response.json({ error: "not found" }, { status: 404 });
}

/** Turn a link's sign-in grant off (tokens stop working). */
async function revokeLink(env: Env, linkId: string, legacyHubId: string): Promise<number> {
  const oauth = env.OAUTH_PROVIDER;
  let n = 0;
  for (const userId of [`link-${linkId}`, legacyHubId]) {
    let cursor: string | undefined;
    do {
      const page = await oauth.listUserGrants(userId, { cursor, limit: 100 });
      for (const g of page.items)
        if (userId !== legacyHubId || (g.metadata as any)?.linkId === linkId) { await oauth.revokeGrant(g.id, userId); n++; }
      cursor = page.cursor;
    } while (cursor);
  }
  return n;
}

/** Links made before multi-hub support were grants under the hub's id: list them in the registry. */
async function adoptLegacyGrants(env: Env, hubId: string): Promise<void> {
  let cursor: string | undefined;
  do {
    const page = await env.OAUTH_PROVIDER.listUserGrants(hubId, { cursor, limit: 100 });
    for (const g of page.items) {
      const m = (g.metadata || {}) as Record<string, any>;
      if (m.linkId) await registry(env).adoptLegacy({ id: m.linkId, name: m.name || "AI assistant", client: m.client || "",
        hubs: [{ id: hubId, label: "Buzzard" }], current: hubId, linked_at: m.linkedAt || g.createdAt * 1000 });
    }
    cursor = page.cursor;
  } while (cursor);
}

const defaultHandler = {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    if (url.pathname === "/authorize") return authorize(request, env);
    if (url.pathname.startsWith("/hub/")) return hubEndpoint(request, env, url.pathname);
    if (url.pathname === "/health") return Response.json({ ok: true, proto: PROTO });
    if (url.pathname === "/") {
      return page("Buzzard relay", `<h1>Buzzard relay</h1>
<p>Connects cloud AI assistants to Buzzard game-show hubs.</p>
<div class="card"><p>Add this as a custom connector in your AI app:</p>
<p><strong>${esc(env.PUBLIC_URL)}/mcp</strong></p>
<p class="sub">You'll be asked for a code from your Buzzard host page (Cloud AI → Link an assistant).</p></div>`);
    }
    return new Response("not found", { status: 404 });
  },
};

// The provider needs the public URL, which comes from the environment: build it on first use.
let provider: OAuthProvider<Env> | null = null;
function getProvider(env: Env): OAuthProvider<Env> {
  if (provider) return provider;
  const base = env.PUBLIC_URL.replace(/\/$/, "");
  provider = new OAuthProvider<Env>({
    apiRoute: "/mcp",
    apiHandler: mcpHandler as any,
    defaultHandler: defaultHandler as any,
    authorizeEndpoint: "/authorize",
    tokenEndpoint: "/oauth/token",
    clientRegistrationEndpoint: "/oauth/register",
    scopesSupported: [SCOPE],
    resourceMetadata: { resource: `${base}/mcp`, authorization_servers: [base] },
    requiredScopes: [SCOPE],
    clientIdMetadataDocumentEnabled: true,
    accessTokenTTL: 3600,
    refreshTokenTTL: 90 * 24 * 3600,      // a link lasts while it is used: each refresh extends it
    refreshTokenIdleTTL: 90 * 24 * 3600,
  } as any);
  return provider;
}

export default {
  fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    return getProvider(env).fetch(request, env, ctx);
  },
};
