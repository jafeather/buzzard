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
import { Registry } from "./registry";

export { HubObject, Registry };

export interface Env {
  OAUTH_KV: KVNamespace;
  HUB: DurableObjectNamespace<HubObject>;
  REGISTRY: DurableObjectNamespace<Registry>;
  PUBLIC_URL: string;          // e.g. https://relay.buzzard.example.com (no trailing slash)
  ENROLL_TOKEN: string;        // Worker secret: lets the owner's hubs register
  OAUTH_PROVIDER: OAuthHelpers;
}

type Props = { hubId: string; linkId: string; name: string };
const SCOPE = "buzzard";

// --- MCP endpoint (token already checked by the provider) ---------------------------------------
const FORWARD_HEADERS = ["content-type", "accept", "mcp-protocol-version", "mcp-session-id"];

const mcpHandler = {
  async fetch(request: Request, env: Env, ctx: ExecutionContext<Props>): Promise<Response> {
    if (request.method !== "POST")
      // Stateless server: no server-sent event stream and no sessions to end.
      return new Response(null, { status: 405, headers: { Allow: "POST" } });
    const p = ctx.props;
    const headers: Record<string, string> = {};
    for (const k of FORWARD_HEADERS) { const v = request.headers.get(k); if (v) headers[k] = v; }
    const body = await request.text();
    const link: Link = { id: p.linkId, name: p.name };
    const r = await env.HUB.get(env.HUB.idFromName(p.hubId)).call(link, headers, body);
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
<p>${who} wants to use your Buzzard hub: write and save games, see the game list and scores.</p>
<p class="sub">Access goes to <strong>${esc(d.redirectHost)}</strong>.${d.redirectIsLoopback ? ` <span class="warn">That's an app on this computer; continue only if you just started connecting from it.</span>` : ""}</p>
<form method="post" class="card" autocomplete="off">
  <input type="hidden" name="handle" value="${esc(handle)}">
  <label for="code">Code from your host page</label>
  <input id="code" name="code" required autofocus inputmode="text" autocapitalize="characters" spellcheck="false" placeholder="ABCD-EFGH" maxlength="12">
  <p class="sub">On the host page: <b>Cloud AI → Link an assistant</b>. Codes work once, for 10 minutes.</p>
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
    const registry = env.REGISTRY.get(env.REGISTRY.idFromName("registry"));
    const r = await registry.redeem(String(form.get("code") || ""), ip);
    if (!r.hubId) {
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
    const { redirectTo } = await oauth.completeAuthorization({
      request: approved.request,
      userId: r.hubId,
      scope: [SCOPE],
      metadata: { linkId, name: label, client: client?.clientName || "", linkedAt: Date.now() },
      props: { hubId: r.hubId, linkId, name: label } satisfies Props,
      revokeExistingGrants: false,
    });
    await env.HUB.get(env.HUB.idFromName(r.hubId)).notify({ t: "linked", link: { id: linkId, name: label } });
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
  const oauth = env.OAUTH_PROVIDER;

  if (path === "/hub/connect") {
    if (request.headers.get("upgrade")?.toLowerCase() !== "websocket")
      return Response.json({ error: "expected a WebSocket" }, { status: 426 });
    return hub.fetch(request);
  }
  if (path === "/hub/api/link-code" && request.method === "POST") {
    const registry = env.REGISTRY.get(env.REGISTRY.idFromName("registry"));
    const { code, expires } = await registry.createCode(auth.hubId);
    return Response.json({ code, expires, url: `${env.PUBLIC_URL}/mcp` });
  }
  if (path === "/hub/api/links" && request.method === "GET") {
    const links = [];
    let cursor: string | undefined;
    do {
      const page = await oauth.listUserGrants(auth.hubId, { cursor, limit: 100 });
      for (const g of page.items) {
        const m = (g.metadata || {}) as Record<string, unknown>;
        links.push({ id: m.linkId, name: m.name, client: m.client, linked_at: m.linkedAt || g.createdAt * 1000, expires_at: g.expiresAt ? g.expiresAt * 1000 : null });
      }
      cursor = page.cursor;
    } while (cursor);
    return Response.json({ links, url: `${env.PUBLIC_URL}/mcp` });
  }
  if (path === "/hub/api/revoke" && request.method === "POST") {
    let linkId = "";
    try { linkId = String(JSON.parse(body).link_id || ""); } catch { /* bad JSON */ }
    let found = 0, cursor: string | undefined;
    do {
      const page = await oauth.listUserGrants(auth.hubId, { cursor, limit: 100 });
      for (const g of page.items)
        if ((g.metadata as any)?.linkId === linkId) { await oauth.revokeGrant(g.id, auth.hubId); found++; }
      cursor = page.cursor;
    } while (cursor);
    return Response.json({ revoked: found });
  }
  if (path === "/hub/api/status" && request.method === "GET") {
    const st = (await hub.status()) as Record<string, unknown>;
    return Response.json({ hub: auth.hubId, proto: PROTO, ...st });
  }
  return Response.json({ error: "not found" }, { status: 404 });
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
