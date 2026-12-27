// Health stats contract v1 (docs/fleet-metrics.md): what a hub may send, what the relay forwards,
// and how the relay reads the ingest's answers. Pure functions, no Cloudflare APIs, so the unit
// tests (test/stats.test.ts) run under plain Node.

export const CONTRACT_V = 1;
export const DATA_MAX_BYTES = 16 * 1024;        // one heartbeat's `data`, UTF-8 JSON
export const BODY_MAX_BYTES = 1024 * 1024;      // one POST to the ingest
export const BATCH_MAX = 50;
export const EVENTS_MAX = 20;
export const DETAIL_MAX = 120;
export const AUDIO_MAX = 8;                     // audio records of each kind in one heartbeat

export type Kind = "metrics" | "hub_connected" | "hub_disconnected";
export type Envelope = {
  v: 1; id: string; kind: Kind; hub_id: string;
  /** Connection number for this hub (+1 per accepted connection). */
  session: number;
  /** Strictly increasing per hub across every envelope the relay makes: the ordering key. */
  order: number;
  received_at: string; data: Record<string, unknown>;
};

// --- the allowlist ----------------------------------------------------------------------------------
type Leaf = "int" | "num" | "str" | "iso" | "bool" | readonly string[];
type Shape = { [k: string]: Leaf | Shape | { list: Shape; max: number } | { nullable: Shape } };

const BUTTON: readonly string[] = ["ok", "missing", "stuck", "error"];
export const REASONS = ["interval", "boot", "game_started", "game_finished", "update", "shutdown", "stats_off"] as const;
export const EVENT_KINDS = ["boot", "shutdown", "game_started", "game_finished", "game_ended_early",
  "update_applied", "update_failed", "error", "button_fault", "ring_fault"] as const;

// Read-aloud audio: one record per game made (or given up), and one per game fetched by a screen.
const AUDIO_JOB: Shape = {
  seq: "int", at: "iso", game: ["board", "ladder"], trigger: ["request", "startup", "settings", "background"],
  outcome: ["ready", "failed", "cancelled"], questions: "int", clips: "int", cached: "int", remote: "int",
  local: "int", remote_failures: "int", fallbacks: "int", wav_fallbacks: "int", elapsed_ms: "int",
  queue_ms: "int", paused_ms: "int", remote_ms: "int", local_ms: "int", encode_ms: "int", write_ms: "int",
  audio_ms: "int", rx_bytes: "int", stored_bytes: "int", vm_samples: "int", vm_wait_ms: "int", vm_synth_ms: "int",
};
const AUDIO_DELIVERY: Shape = {
  seq: "int", at: "iso", client: ["web", "apple", "unknown"], outcome: ["ready", "failed", "timeout", "no_screen"],
  expected: "int", fetched: "int", elapsed_ms: "int",
};

const HEARTBEAT: Shape = {
  seq: "int", sent_at: "iso", reason: REASONS, stats_gen: "int",
  hub: { version: "str", updated_at: "iso", boot_id: "str", uptime_s: "int", theme: "str", sim: "bool" },
  system: { cpu_temp_c: "num", load1: "num", mem_used_pct: "int", disk_used_pct: "int",
    net: ["wifi", "ethernet"], wifi_rssi_dbm: "int", throttled: "str" },
  app: { tv_screens: "int", host_pages: "int", phase: "str",
    buttons: { host: BUTTON, red: BUTTON, green: BUTTON, blue: BUTTON, yellow: BUTTON },
    ring: BUTTON, cloud_calls_since_boot: "int" },
  counters: { games_started: "int", games_finished: "int", clues_played: "int", buzzes: "int",
    ai_games_saved: "int", errors: "int" },
  last_game: { nullable: { started_at: "iso", finished_at: "iso", players: "int", clues: "int" } },
  events: { list: { at: "iso", kind: EVENT_KINDS, detail: "str" }, max: EVENTS_MAX },
  audio_jobs: { list: AUDIO_JOB, max: AUDIO_MAX }, audio_deliveries: { list: AUDIO_DELIVERY, max: AUDIO_MAX },
  audio_queue: "int", audio_dropped: "int",       // null: a hub that doesn't measure this yet
};
const REQUIRED = ["seq", "sent_at", "reason", "stats_gen"];
const ISO = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)$/;

function leaf(t: Leaf, v: unknown): unknown {
  if (v === null || v === undefined) return null;
  if (Array.isArray(t)) return typeof v === "string" && t.includes(v) ? v : null;
  switch (t) {
    case "int": return Number.isSafeInteger(v) ? v : null;
    case "num": return typeof v === "number" && Number.isFinite(v) ? v : null;
    case "bool": return typeof v === "boolean" ? v : null;
    case "iso": return typeof v === "string" && ISO.test(v) && !isNaN(Date.parse(v)) ? v : null;
    case "str": return typeof v === "string" ? v.slice(0, DETAIL_MAX) : null;
  }
  return null;
}

function shape(s: Shape, v: unknown): Record<string, unknown> | null {
  if (!v || typeof v !== "object" || Array.isArray(v)) return null;
  const out: Record<string, unknown> = {};
  for (const [k, t] of Object.entries(s)) {
    const x = (v as Record<string, unknown>)[k];
    if (typeof t === "string" || Array.isArray(t)) out[k] = leaf(t as Leaf, x);
    else if ("list" in t) out[k] = Array.isArray(x)
      ? x.slice(-(t.max as number)).map((i) => shape(t.list as Shape, i))
        .filter((i) => i !== null && Object.values(i).every((x) => x !== null)) : [];   // a bad item is dropped whole
    else if ("nullable" in t) out[k] = shape(t.nullable as Shape, x);
    else out[k] = shape(t as Shape, x);
  }
  return out;
}

export const bytes = (v: unknown): number => new TextEncoder().encode(JSON.stringify(v)).length;

export type Checked = { ok: true; data: Record<string, unknown> } | { ok: false; why: "invalid" | "size" };

/** Keep only the contract's fields, at the contract's types (anything else is dropped or null).
 *  A stats_off marker keeps only seq, sent_at, reason and stats_gen: no measurements. */
export function sanitize(raw: unknown): Checked {
  if (bytes(raw ?? null) > 4 * DATA_MAX_BYTES) return { ok: false, why: "size" };
  const d = shape(HEARTBEAT, raw);
  if (!d || REQUIRED.some((k) => d[k] === null)) return { ok: false, why: "invalid" };
  const data = d.reason === "stats_off"
    ? { seq: d.seq, sent_at: d.sent_at, reason: d.reason, stats_gen: d.stats_gen } : d;
  if (bytes(data) > DATA_MAX_BYTES) return { ok: false, why: "size" };
  return { ok: true, data };
}

// --- opt-out ------------------------------------------------------------------------------------------
export type StatsState = { on: boolean; gen: number };

/** Apply a hub's claim (hello, heartbeat or marker). Only a strictly newer generation changes
 *  anything, so a late, queued or replayed message can never switch collection back on. */
export function applyState(cur: StatsState | undefined, claim: StatsState): { next: StatsState; changed: boolean } {
  const base = cur ?? { on: true, gen: -1 };
  if (!Number.isSafeInteger(claim.gen) || claim.gen <= base.gen) return { next: base, changed: false };
  return { next: { on: !!claim.on, gen: claim.gen }, changed: true };
}

/** Should this heartbeat be forwarded, given the newest state? */
export function admits(state: StatsState, data: Record<string, unknown>): boolean {
  return data.reason === "stats_off" ? state.on === false && data.stats_gen === state.gen
    : state.on && data.stats_gen === state.gen;
}

// --- the ingest's answer ------------------------------------------------------------------------------
export type Verdict =
  | { do: "done" }                                // stored (or already had it)
  | { do: "retry"; after_ms: number }             // try the same batch again later
  | { do: "auth"; after_ms: number }              // credentials or Access policy: park, retry slowly
  | { do: "reject" };                             // the ingest won't take it: isolate the bad item

export const RETRY_MIN_MS = 60_000, RETRY_MAX_MS = 30 * 60_000, AUTH_RETRY_MS = 30 * 60_000;

export function backoff(attempt: number, min = RETRY_MIN_MS, max = RETRY_MAX_MS): number {
  return Math.min(max, min * 2 ** Math.max(0, attempt));
}

export function retryAfterMs(header: string | null, now = Date.now()): number | null {
  if (!header) return null;
  const s = Number(header);
  if (Number.isFinite(s) && s >= 0) return s * 1000;
  const t = Date.parse(header);
  return isNaN(t) ? null : Math.max(0, t - now);
}

/** status 0 = no answer (network error or timeout). */
export function classify(status: number, retryAfter: string | null, attempt: number,
                         min = RETRY_MIN_MS, max = RETRY_MAX_MS): Verdict {
  if (status >= 200 && status < 300) return { do: "done" };
  // 30 x the first retry delay: 30 minutes in production
  if (status === 401 || status === 403) return { do: "auth", after_ms: Math.min(AUTH_RETRY_MS, 30 * min) };
  if (status === 0 || status === 408 || status === 425 || status === 429 || status >= 500) {
    const ra = retryAfterMs(retryAfter);
    const wait = ra === null ? backoff(attempt, min, max) : Math.min(Math.max(ra, min / 4), 6 * 3600_000);
    return { do: "retry", after_ms: wait };
  }
  return { do: "reject" };                        // 400, 404, 409, 413, 415, 422, ...
}

/** The next batch to send: oldest first, at most `max` items and BODY_MAX_BYTES of JSON. */
export function nextBatch(box: Envelope[], max = BATCH_MAX): Envelope[] {
  const out: Envelope[] = [];
  let size = 12;                                  // {"items":[]}
  for (const e of box) {
    const b = bytes(e) + 1;
    if (out.length >= max || (out.length && size + b > BODY_MAX_BYTES)) break;
    out.push(e);
    size += b;
  }
  return out;
}

/** Hubs allowed to send stats: "*" for all, or a comma list of hub ids. Unset = none. */
export function allowed(list: string | undefined, hubId: string): boolean {
  const l = (list || "").split(",").map((s) => s.trim()).filter(Boolean);
  return l.includes("*") || l.includes(hubId);
}

export const nowIso = (t = Date.now()): string => new Date(t).toISOString();
