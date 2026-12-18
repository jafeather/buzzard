// One Durable Object per hub: holds the hub's WebSocket (hibernating while idle) and forwards
// MCP requests from cloud assistants to it. Knows nothing about tools: the hub decides.
import { DurableObject } from "cloudflare:workers";
import type { Env } from "./index";
import { admits, allowed, applyState, BATCH_MAX, classify, nextBatch, nowIso, RETRY_MAX_MS, RETRY_MIN_MS,
  sanitize, type Envelope, type Kind, type StatsState } from "./stats";

export type { Envelope };

export const PROTO = 1;
const CALL_TIMEOUT_MS = 25_000;
const RATE_PER_MIN = 120;              // per linked assistant
const MAX_BODY = 8 * 1024 * 1024;     // room for a player picture (base64) in set_player_avatar
const QUEUE_MAX = 20, QUEUE_TTL_MS = 7 * 24 * 3600_000;   // games saved while the hub is off

// Health stats (docs/fleet-metrics.md): heartbeats are checked against the contract, stamped and
// forwarded to the owner's ingest URL. The relay keeps them only until the ingest takes them.
const METRICS_BURST = 5, METRICS_REFILL_MS = 30_000;   // heartbeats: one per 30 s, bursts of 5
const OUTBOX_MAX = 500, OUTBOX_TTL_MS = 48 * 3600_000;
// A hub pings every 30 s. Silent this long = gone (a pulled plug never closes the connection).
const DEAD_AFTER_MS = 75_000, LIVENESS_EVERY_MS = 20_000;

type Diag = { problem: string | null; problem_at: string | null; last_ok_at: string | null;
  /** For finding a refusal in the ingest's Cloudflare logs: no body or payload is kept. */
  problem_ray?: string | null; problem_source?: string | null;
  rejected: Record<string, number>; dropped: Record<string, number> };
type Attachment = { connected_at: number; session: number; app: string | null; proto: number | null;
  last_msg: number; gone?: boolean };

type Queued = { link: Link; headers: Record<string, string>; body: string; at: number };

export type Link = { id: string; name: string };
export type Reply = { status: number; headers: Record<string, string>; body: string };

type Pending = { resolve: (r: Reply) => void; timer: ReturnType<typeof setTimeout> };

export class HubObject extends DurableObject<Env> {
  private pending = new Map<string, Pending>();
  private rate = new Map<string, { minute: number; n: number }>();
  private bucket = { tokens: METRICS_BURST, at: Date.now() };
  private flushing = false;

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    // Keep-alives answered without waking the object.
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('{"t":"ping"}', '{"t":"pong"}'));
  }

  async getKey(): Promise<string | null> {
    return (await this.ctx.storage.get<string>("key")) ?? null;
  }

  async setKey(key: string): Promise<void> {
    await this.ctx.storage.put("key", key);
  }

  async status(): Promise<Record<string, unknown>> {
    const ws = this.socket();
    const info = ws ? (ws.deserializeAttachment() as Record<string, unknown>) : null;
    return { connected: !!ws, ...(info || {}), last_seen: await this.ctx.storage.get("last_seen") };
  }

  // The Worker has already checked the hub's signature.
  async fetch(request: Request): Promise<Response> {
    if (request.headers.get("upgrade")?.toLowerCase() !== "websocket")
      return new Response("expected a WebSocket", { status: 426 });
    for (const old of this.ctx.getWebSockets()) {
      try {
        old.serializeAttachment({ ...(old.deserializeAttachment() || {}), gone: true });   // not a disconnect
        old.close(4000, "replaced by a newer connection");
      } catch { /* already gone */ }
    }
    const pair = new WebSocketPair();
    const [client, server] = Object.values(pair);
    this.ctx.acceptWebSocket(server);
    const session = ((await this.ctx.storage.get<number>("session")) || 0) + 1;
    await this.ctx.storage.put("session", session);
    const att: Attachment = { connected_at: Date.now(), session, app: null, proto: null, last_msg: Date.now() };
    server.serializeAttachment(att);
    await this.ctx.storage.put("last_seen", Date.now());
    const hubId = request.headers.get("x-buzzard-verified-hub");
    if (hubId) await this.ctx.storage.put("hub_id", hubId);
    // hub_connected is sent on the hub's hello, which says whether stats are on.
    return new Response(null, { status: 101, webSocket: client });
  }

  private socket(): WebSocket | null {
    const all = this.ctx.getWebSockets().filter((w) => !(w.deserializeAttachment() as Attachment | null)?.gone);
    return all.length ? all[all.length - 1] : null;
  }

  /** Forward one MCP HTTP request (already authorized for this hub) and wait for the answer. */
  async call(link: Link, headers: Record<string, string>, body: string): Promise<Reply> {
    const offline = (msg: string): Reply => jsonRpcError(body, msg);
    if (body.length > MAX_BODY) return { status: 413, headers: {}, body: "request too large" };
    const minute = Math.floor(Date.now() / 60000);
    const r = this.rate.get(link.id);
    if (r && r.minute === minute && r.n >= RATE_PER_MIN) return { status: 429, headers: { "retry-after": "60" }, body: "too many requests" };
    this.rate.set(link.id, { minute, n: r && r.minute === minute ? r.n + 1 : 1 });

    const ws = this.socket();
    if (!ws) {
      if (isSaveGame(body)) return this.enqueue(link, headers, body);
      return offline("The Buzzard hub is offline (turned off or no internet). Try again once it's on.");
    }
    const id = crypto.randomUUID();
    const reply = new Promise<Reply>((resolve) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        resolve(offline("The Buzzard hub didn't answer in time. Try again."));
      }, CALL_TIMEOUT_MS);
      this.pending.set(id, { resolve, timer });
    });
    try {
      ws.send(JSON.stringify({ t: "rpc", id, link, headers, body }));
    } catch {
      const p = this.pending.get(id);
      if (p) { clearTimeout(p.timer); this.pending.delete(id); }
      return offline("The Buzzard hub is offline (lost connection). Try again in a minute.");
    }
    return reply;
  }

  /** The hub is off: keep a save_game until it's back (up to a week), and say so. */
  private async enqueue(link: Link, headers: Record<string, string>, body: string): Promise<Reply> {
    const now = Date.now();
    const q = ((await this.ctx.storage.get<Queued[]>("queue")) || []).filter((x) => now - x.at < QUEUE_TTL_MS);
    let id: unknown = null;
    try { id = JSON.parse(body).id ?? null; } catch { /* checked by isSaveGame */ }
    if (q.length >= QUEUE_MAX)
      return jsonRpcError(body, "The Buzzard hub is offline and already has 20 games waiting. Try again once it's on.");
    q.push({ link, headers, body, at: now });
    await this.ctx.storage.put("queue", q);
    const text = "The Buzzard hub is offline right now, so this game is queued. It will be saved automatically " +
      `when the hub is back online (kept for 7 days; ${q.length} waiting). Tell the user it's queued, not saved yet.`;
    return { status: 200, headers: { "content-type": "application/json" },
      body: JSON.stringify({ jsonrpc: "2.0", id, result: { content: [{ type: "text", text }],
        structuredContent: { queued: true, waiting: q.length }, isError: false } }) };
  }

  /** The hub is back: hand it what was queued, oldest first. */
  private async flushQueue(): Promise<void> {
    const now = Date.now();
    const q = ((await this.ctx.storage.get<Queued[]>("queue")) || []).filter((x) => now - x.at < QUEUE_TTL_MS);
    if (!q.length) return;
    await this.ctx.storage.delete("queue");
    for (const item of q) await this.call(item.link, item.headers, item.body);   // re-queued if it drops again
  }

  async queued(): Promise<number> {
    return ((await this.ctx.storage.get<Queued[]>("queue")) || []).length;
  }

  /** Ask the hub to forget a link right away (the relay also revokes the grant). */
  async notify(msg: Record<string, unknown>): Promise<boolean> {
    const ws = this.socket();
    if (!ws) return false;
    try { ws.send(JSON.stringify(msg)); return true; } catch { return false; }
  }

  async webSocketMessage(ws: WebSocket, data: string | ArrayBuffer): Promise<void> {
    let msg: any;
    try { msg = JSON.parse(typeof data === "string" ? data : new TextDecoder().decode(data)); } catch { return; }
    const att = ws.deserializeAttachment() as Attachment;
    if (att) ws.serializeAttachment({ ...att, last_msg: Date.now() });
    if (msg.t === "rpc_result" && typeof msg.id === "string") {
      const p = this.pending.get(msg.id);
      if (!p) return;
      clearTimeout(p.timer);
      this.pending.delete(msg.id);
      const headers: Record<string, string> = {};
      for (const [k, v] of Object.entries(msg.headers || {}))
        if (["content-type", "mcp-session-id", "mcp-protocol-version"].includes(k.toLowerCase())) headers[k] = String(v);
      p.resolve({ status: Number(msg.status) || 502, headers, body: String(msg.body ?? "") });
    } else if (msg.t === "hello") {
      ws.serializeAttachment({ ...(ws.deserializeAttachment() || {}), app: String(msg.app || ""), proto: Number(msg.proto) || null });
      ws.send(JSON.stringify({ t: "welcome", proto: PROTO }));
      await this.ctx.storage.put("last_seen", Date.now());
      this.ctx.waitUntil(this.flushQueue());
      // Hubs before stats existed send no state: stats are on by default (generation 0).
      const claim = msg.stats && typeof msg.stats === "object"
        ? { on: !!msg.stats.on, gen: Number(msg.stats.gen) } : { on: true, gen: 0 };
      await this.hello(ws, claim);
    } else if (msg.t === "metrics") {
      await this.metrics(ws, msg.data);
    }
  }

  async webSocketClose(ws: WebSocket, code: number): Promise<void> {
    try { ws.close(code === 1005 ? 1000 : code, "bye"); } catch { /* closed */ }
    await this.ctx.storage.put("last_seen", Date.now());
    const att = ws.deserializeAttachment() as Attachment | null;
    if (!att || att.gone) return;                 // already reported (keepalive timeout)
    ws.serializeAttachment({ ...att, gone: true });
    // A newer connection replaced this one: the hub is still up, and that session is newer.
    if (this.ctx.getWebSockets().some((w) => w !== ws && !(w.deserializeAttachment() as Attachment | null)?.gone)) return;
    await this.lifecycle("hub_disconnected", att.session, { code, reason: "closed" });
  }

  async webSocketError(ws: WebSocket): Promise<void> {
    await this.webSocketClose(ws, 1006);
  }

  // --- health stats -------------------------------------------------------------------------------
  private async statsOn(): Promise<boolean> {
    if (!this.env.METRICS_URL) return false;
    const hubId = await this.ctx.storage.get<string>("hub_id");
    if (!hubId || !allowed(this.env.METRICS_HUBS, hubId)) return false;
    return ((await this.ctx.storage.get<StatsState>("stats")) ?? { on: true, gen: -1 }).on;
  }

  /** A hub's statement of its stats switch (hello, heartbeat or marker). Newer generations only. */
  private async claim(claim: StatsState): Promise<{ state: StatsState; changed: boolean }> {
    const { next, changed } = applyState(await this.ctx.storage.get<StatsState>("stats"), claim);
    if (changed) {
      await this.ctx.storage.put("stats", next);
      if (!next.on) await this.ctx.storage.put("outbox", []);   // opted out: drop everything waiting
    }
    return { state: next, changed };
  }

  private async hello(ws: WebSocket, claim: StatsState): Promise<void> {
    await this.claim(claim);
    // A hub reconnecting (or restarted by its owner) retries a credentials problem right away,
    // instead of waiting out the 30-minute pause: the secrets may have just been fixed.
    const d = await this.ctx.storage.get<Diag>("stats_diag");
    if (d?.problem?.startsWith("ingest refused")) await this.ctx.storage.delete(["retry_at", "attempt"]);
    const att = ws.deserializeAttachment() as Attachment;
    if (await this.statsOn()) {
      await this.lifecycle("hub_connected", att.session, {});
      await this.schedule();
    }
  }

  /** A heartbeat (or the final stats_off marker) from the hub. */
  private async metrics(ws: WebSocket, raw: unknown): Promise<void> {
    if (!this.env.METRICS_URL) return;
    const att = ws.deserializeAttachment() as Attachment;
    const checked = sanitize(raw);
    if (!checked.ok) return this.count("dropped", checked.why);
    const data = checked.data;
    const marker = data.reason === "stats_off";
    const { state, changed } = await this.claim({ on: !marker, gen: data.stats_gen as number });
    if (!admits(state, data)) return this.count("dropped", "stale_gen");
    if (marker) {
      // Delivered once per generation, then acknowledged so the hub stops resending it.
      if ((await this.ctx.storage.get<number>("marker_gen")) !== state.gen) {
        await this.ctx.storage.put("marker_gen", state.gen);
        await this.emit("metrics", att.session, data);
      }
      try { ws.send(JSON.stringify({ t: "stats_ack", gen: state.gen })); } catch { /* resent next connect */ }
      return;
    }
    if (!(await this.statsOn())) return;
    if (changed) await this.lifecycle("hub_connected", att.session, {});   // switched back on mid-session
    if (!this.take()) return this.count("dropped", "rate");
    await this.emit("metrics", att.session, data);
  }

  private take(): boolean {
    const now = Date.now(), b = this.bucket;
    b.tokens = Math.min(METRICS_BURST, b.tokens + (now - b.at) / (Number(this.env.METRICS_REFILL_MS) || METRICS_REFILL_MS));
    b.at = now;
    if (b.tokens < 1) return false;
    b.tokens -= 1;
    return true;
  }

  private async lifecycle(kind: Kind, session: number, data: Record<string, unknown>): Promise<void> {
    if (await this.statsOn()) await this.emit(kind, session, data);
  }

  /** Stamp and queue one envelope; `order` is strictly increasing per hub (the ordering key). */
  private async emit(kind: Kind, session: number, data: Record<string, unknown>): Promise<void> {
    const hubId = await this.ctx.storage.get<string>("hub_id");
    if (!this.env.METRICS_URL || !hubId || !allowed(this.env.METRICS_HUBS, hubId)) return;
    const order = ((await this.ctx.storage.get<number>("order")) || 0) + 1;
    await this.ctx.storage.put("order", order);
    const env: Envelope = { v: 1, id: crypto.randomUUID(), kind, hub_id: hubId, session, order,
      received_at: nowIso(), data };
    const box = this.prune((await this.ctx.storage.get<Envelope[]>("outbox")) || []);
    box.push(env);
    if (box.length > OUTBOX_MAX) await this.count("dropped", "outbox_full", box.length - OUTBOX_MAX);
    await this.ctx.storage.put("outbox", box.slice(-OUTBOX_MAX));
    this.ctx.waitUntil(this.flush());
  }

  private prune(box: Envelope[]): Envelope[] {
    const cutoff = Date.now() - OUTBOX_TTL_MS;
    return box.filter((e) => Date.parse(e.received_at) >= cutoff).slice(-OUTBOX_MAX);
  }

  private retryMin(): number { return Number(this.env.METRICS_RETRY_MIN_MS) || RETRY_MIN_MS; }

  /** Send what's waiting, oldest first. Retries keep each envelope's id; a batch the ingest
   *  rejects for good is split until the bad envelope is alone, which is then dropped (counted). */
  private async flush(): Promise<void> {
    if (this.flushing || !this.env.METRICS_URL) return;
    if (((await this.ctx.storage.get<number>("retry_at")) || 0) > Date.now()) return;
    this.flushing = true;
    try {
      for (;;) {
        const box = this.prune((await this.ctx.storage.get<Envelope[]>("outbox")) || []);
        if (!box.length) { await this.ctx.storage.delete(["retry_at", "attempt"]); return; }
        const limit = (await this.ctx.storage.get<number>("batch_limit")) || BATCH_MAX;
        const batch = nextBatch(box, limit);
        let status = 0, retryAfter: string | null = null, ray: string | null = null, source: string | null = null;
        try {
          const id = (this.env.METRICS_ACCESS_CLIENT_ID || "").trim();
          const secret = (this.env.METRICS_ACCESS_CLIENT_SECRET || "").trim();
          const r = await fetch(this.env.METRICS_URL.trim(), {
            method: "POST", body: JSON.stringify({ items: batch }), signal: AbortSignal.timeout(10_000),
            headers: { "content-type": "application/json", "user-agent": `buzzard-relay/${PROTO}`,
              ...(id ? { "CF-Access-Client-Id": id, "CF-Access-Client-Secret": secret } : {}) },
            redirect: "manual",                   // an Access login redirect is a credentials problem
          });
          status = r.status >= 300 && r.status < 400 ? 401 : r.status;
          retryAfter = r.headers.get("retry-after");
          ray = r.headers.get("cf-ray");
          if (status >= 400) {
            // Who refused: Cloudflare Access, a Cloudflare rule (error code 10xx), or the ingest itself.
            const text = (await r.text()).slice(0, 4000);
            const code = text.match(/error code:?\s*(1\d{3})/i)?.[1];
            source = r.status >= 300 && r.status < 400 ? "redirect (Access login)"
              : code ? `Cloudflare error ${code}` : /cloudflare access|cf-access|access denied/i.test(text) ? "Cloudflare Access"
              : (r.headers.get("content-type") || "").includes("json") ? "ingest (JSON reply)" : "unknown";
          } else {
            await r.body?.cancel();
          }
        } catch { status = 0; }
        const attempt = (await this.ctx.storage.get<number>("attempt")) || 0;
        const v = classify(status, retryAfter, attempt, this.retryMin(), RETRY_MAX_MS);
        if (v.do === "done") {
          const sent = new Set(batch.map((e) => e.id));
          const now = (await this.ctx.storage.get<Envelope[]>("outbox")) || [];
          await this.ctx.storage.put("outbox", now.filter((e) => !sent.has(e.id)));
          await this.ctx.storage.delete(["retry_at", "attempt"]);
          await this.diag((d) => { d.problem = null; d.problem_at = null; d.problem_ray = null; d.problem_source = null; d.last_ok_at = nowIso(); });
          continue;
        }
        if (v.do === "reject") {
          if (batch.length > 1) { await this.ctx.storage.put("batch_limit", Math.ceil(batch.length / 2)); continue; }
          const bad = batch[0];
          const now = (await this.ctx.storage.get<Envelope[]>("outbox")) || [];
          await this.ctx.storage.put("outbox", now.filter((e) => e.id !== bad.id));
          await this.ctx.storage.delete("batch_limit");
          await this.diag((d) => { d.rejected[`${status}:${bad.kind}`] = (d.rejected[`${status}:${bad.kind}`] || 0) + 1; });
          continue;
        }
        // retry or auth: keep the queue, try again later
        await this.ctx.storage.put("attempt", attempt + 1);
        await this.ctx.storage.put("retry_at", Date.now() + v.after_ms);
        await this.diag((d) => {
          d.problem = v.do === "auth" ? `ingest refused the relay's credentials (${status})`
            : status ? `ingest answered ${status}` : "ingest unreachable";
          d.problem_at = nowIso();
          d.problem_ray = ray;
          d.problem_source = source;
        });
        await this.schedule();
        return;
      }
    } finally {
      this.flushing = false;
    }
  }

  private async diag(f: (d: Diag) => void): Promise<void> {
    const d = (await this.ctx.storage.get<Diag>("stats_diag")) ||
      { problem: null, problem_at: null, last_ok_at: null, rejected: {}, dropped: {} };
    f(d);
    await this.ctx.storage.put("stats_diag", d);
  }

  private async count(group: "dropped", why: string, n = 1): Promise<void> {
    await this.diag((d) => { d[group][why] = (d[group][why] || 0) + n; });
  }

  /** One alarm does two jobs: the ingest retry, and noticing a hub that went silent. */
  private async schedule(): Promise<void> {
    const times: number[] = [];
    const retry = await this.ctx.storage.get<number>("retry_at");
    if (retry) times.push(retry);
    if (this.socket() && (await this.statsOn())) times.push(Date.now() + LIVENESS_EVERY_MS);
    if (!times.length) return;
    const next = Math.min(...times), cur = await this.ctx.storage.getAlarm();
    if (!cur || cur > next || cur < Date.now()) await this.ctx.storage.setAlarm(next);
  }

  async alarm(): Promise<void> {
    const ws = this.socket();
    if (ws) {
      const att = ws.deserializeAttachment() as Attachment;
      const pinged = this.ctx.getWebSocketAutoResponseTimestamp(ws)?.getTime() || 0;
      const last = Math.max(att.last_msg || 0, pinged, att.connected_at);
      if (Date.now() - last > DEAD_AFTER_MS) {
        ws.serializeAttachment({ ...att, gone: true });
        try { ws.close(4408, "no keepalive"); } catch { /* gone */ }
        await this.lifecycle("hub_disconnected", att.session,
          { code: 4408, reason: "timeout", silent_ms: Date.now() - last });
      }
    }
    await this.flush();
    await this.schedule();
  }

  async statsStatus(): Promise<Record<string, unknown>> {
    return {
      forwarding: await this.statsOn(),
      config: await this.configPrint(),
      waiting: ((await this.ctx.storage.get<Envelope[]>("outbox")) || []).length,
      ...((await this.ctx.storage.get<Diag>("stats_diag")) || {}),
    };
  }

  /** Enough to tell whether the deployed settings match the ones the owner meant, and nothing to
   *  reuse: the URL, lengths, and the first 8 hex of each value's SHA-256 (compare with
   *  `printf %s "$VALUE" | shasum -a 256 | cut -c1-8`). Surrounding spaces are noted, then ignored. */
  private async configPrint(): Promise<Record<string, unknown>> {
    const fp = async (v: string | undefined) => {
      if (!v) return null;
      const h = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(v.trim())));
      return { len: v.trim().length, sha256_8: [...h.slice(0, 4)].map((b) => b.toString(16).padStart(2, "0")).join(""),
        ...(v !== v.trim() ? { had_spaces: true } : {}) };
    };
    return { url: this.env.METRICS_URL?.trim() || null, client_id: await fp(this.env.METRICS_ACCESS_CLIENT_ID),
      client_secret: await fp(this.env.METRICS_ACCESS_CLIENT_SECRET) };
  }

  async outboxSize(): Promise<number> {
    return ((await this.ctx.storage.get<Envelope[]>("outbox")) || []).length;
  }
}

function isSaveGame(body: string): boolean {
  try { const m = JSON.parse(body); return m?.method === "tools/call" && m?.params?.name === "save_game"; } catch { return false; }
}

/** A JSON-RPC error for the request in `body` (MCP clients show its message to the user). */
function jsonRpcError(body: string, message: string): Reply {
  let id: unknown = null;
  try { id = JSON.parse(body)?.id ?? null; } catch { /* not JSON */ }
  if (id === null) return { status: 503, headers: { "content-type": "text/plain" }, body: message };
  return {
    status: 200, headers: { "content-type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id, error: { code: -32001, message } }),
  };
}
