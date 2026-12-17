// One Durable Object per hub: holds the hub's WebSocket (hibernating while idle) and forwards
// MCP requests from cloud assistants to it. Knows nothing about tools: the hub decides.
import { DurableObject } from "cloudflare:workers";
import type { Env } from "./index";

export const PROTO = 1;
const CALL_TIMEOUT_MS = 25_000;
const RATE_PER_MIN = 120;              // per linked assistant
const MAX_BODY = 8 * 1024 * 1024;     // room for a player picture (base64) in set_player_avatar
const QUEUE_MAX = 20, QUEUE_TTL_MS = 7 * 24 * 3600_000;   // games saved while the hub is off

// Health stats: the hub's heartbeats are stamped and forwarded to the owner's ingest URL, nothing
// more. The relay keeps them only until the ingest takes them (docs/fleet-metrics.md).
const METRICS_KEYS = ["seq", "sent_at", "reason", "hub", "system", "app", "counters", "last_game", "events"];
const METRICS_MAX = 16 * 1024;                  // one heartbeat's data, as JSON
const METRICS_BURST = 5, METRICS_REFILL_MS = 30_000;   // one per 30 s, bursts of 5
const OUTBOX_MAX = 500, OUTBOX_TTL_MS = 48 * 3600_000, BATCH = 50;
const RETRY_MIN_MS = 60_000, RETRY_MAX_MS = 30 * 60_000;

export type Envelope = { v: 1; id: string; kind: "metrics" | "hub_connected" | "hub_disconnected";
  hub_id: string; received_at: string; data: Record<string, unknown> };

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
      try { old.close(4000, "replaced by a newer connection"); } catch { /* already gone */ }
    }
    const pair = new WebSocketPair();
    const [client, server] = Object.values(pair);
    this.ctx.acceptWebSocket(server);
    server.serializeAttachment({ connected_at: Date.now(), app: null, proto: null });
    await this.ctx.storage.put("last_seen", Date.now());
    const hubId = request.headers.get("x-buzzard-verified-hub");
    if (hubId) await this.ctx.storage.put("hub_id", hubId);
    await this.emit("hub_connected", {});
    return new Response(null, { status: 101, webSocket: client });
  }

  private socket(): WebSocket | null {
    const all = this.ctx.getWebSockets();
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
    } else if (msg.t === "metrics") {
      await this.metrics(msg.data);
    }
  }

  async webSocketClose(ws: WebSocket, code: number): Promise<void> {
    try { ws.close(code === 1005 ? 1000 : code, "bye"); } catch { /* closed */ }
    await this.ctx.storage.put("last_seen", Date.now());
    // A newer connection replaced this one: the hub is still up.
    if (!this.ctx.getWebSockets().some((w) => w !== ws)) await this.emit("hub_disconnected", { code });
  }

  async webSocketError(ws: WebSocket): Promise<void> {
    await this.webSocketClose(ws, 1006);
  }

  // --- health stats -------------------------------------------------------------------------------
  /** A heartbeat from the hub: check it, keep only the contract's keys, pass it on. */
  private async metrics(data: unknown): Promise<void> {
    if (!this.env.METRICS_URL || !data || typeof data !== "object" || Array.isArray(data)) return;
    const now = Date.now();
    const b = this.bucket;
    b.tokens = Math.min(METRICS_BURST, b.tokens + (now - b.at) / METRICS_REFILL_MS);
    b.at = now;
    if (b.tokens < 1) return;                     // too many: dropped
    b.tokens -= 1;
    const clean: Record<string, unknown> = {};
    for (const k of METRICS_KEYS) if (k in (data as any)) clean[k] = (data as any)[k];
    if (JSON.stringify(clean).length > METRICS_MAX) return;
    await this.emit("metrics", clean);
  }

  private async emit(kind: Envelope["kind"], data: Record<string, unknown>): Promise<void> {
    if (!this.env.METRICS_URL) return;
    const hubId = await this.ctx.storage.get<string>("hub_id");
    if (!hubId) return;
    const env: Envelope = { v: 1, id: crypto.randomUUID(), kind, hub_id: hubId,
      received_at: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"), data };
    const box = this.prune((await this.ctx.storage.get<Envelope[]>("outbox")) || []);
    box.push(env);
    await this.ctx.storage.put("outbox", box.slice(-OUTBOX_MAX));
    this.ctx.waitUntil(this.flush());
  }

  private prune(box: Envelope[]): Envelope[] {
    const cutoff = Date.now() - OUTBOX_TTL_MS;
    return box.filter((e) => Date.parse(e.received_at) >= cutoff).slice(-OUTBOX_MAX);
  }

  /** Send what's waiting, oldest first, in batches. On failure retry later (alarm, backing off). */
  private async flush(): Promise<void> {
    if (this.flushing || !this.env.METRICS_URL) return;
    this.flushing = true;
    try {
      for (;;) {
        const box = this.prune((await this.ctx.storage.get<Envelope[]>("outbox")) || []);
        if (!box.length) { await this.ctx.storage.delete("retry_ms"); return; }
        const batch = box.slice(0, BATCH);
        let ok = false;
        try {
          const r = await fetch(this.env.METRICS_URL, {
            method: "POST", body: JSON.stringify({ items: batch }), signal: AbortSignal.timeout(10_000),
            headers: { "content-type": "application/json", "user-agent": `buzzard-relay/${PROTO}`,
              ...(this.env.METRICS_ACCESS_CLIENT_ID ? {
                "cf-access-client-id": this.env.METRICS_ACCESS_CLIENT_ID,
                "cf-access-client-secret": this.env.METRICS_ACCESS_CLIENT_SECRET || "" } : {}) },
          });
          ok = r.ok;
          await r.body?.cancel();
        } catch { ok = false; }
        if (!ok) {
          const wait = Math.min(RETRY_MAX_MS, ((await this.ctx.storage.get<number>("retry_ms")) || RETRY_MIN_MS / 2) * 2);
          await this.ctx.storage.put("retry_ms", wait);
          if (!(await this.ctx.storage.getAlarm())) await this.ctx.storage.setAlarm(Date.now() + wait);
          return;
        }
        const sent = new Set(batch.map((e) => e.id));
        const now = (await this.ctx.storage.get<Envelope[]>("outbox")) || [];
        await this.ctx.storage.put("outbox", now.filter((e) => !sent.has(e.id)));
        await this.ctx.storage.delete("retry_ms");
      }
    } finally {
      this.flushing = false;
    }
  }

  async alarm(): Promise<void> {
    await this.flush();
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
