// Unit tests for the health stats contract (src/stats.ts). Run: npm test
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { test } from "node:test";
import { admits, allowed, applyState, bytes, classify, DATA_MAX_BYTES, nextBatch, retryAfterMs, sanitize,
  type Envelope } from "../src/stats.ts";

const fixtures = new URL("./fixtures/", import.meta.url);
const load = (f: string) => JSON.parse(readFileSync(new URL(f, fixtures), "utf8"));
const beat = () => structuredClone(load("heartbeat-interval.json").data);
const NO_AUDIO = { audio_jobs: [], audio_deliveries: [], audio_queue: null, audio_dropped: null };   // an older hub
const JOB = { seq: 1, at: "2026-12-27T12:00:00Z", game: "board", trigger: "request", outcome: "ready", questions: 2,
  clips: 3, cached: 1, remote: 1, local: 1, remote_failures: 1, fallbacks: 1, wav_fallbacks: 0, elapsed_ms: 8000,
  queue_ms: 1000, paused_ms: 0, remote_ms: 4000, local_ms: 2000, encode_ms: 500, write_ms: 100, audio_ms: 12000,
  rx_bytes: 240000, stored_bytes: 50000, vm_samples: 1, vm_wait_ms: 400, vm_synth_ms: 3000 };
const DELIVERY = { seq: 1, at: "2026-12-27T12:00:02.123456Z", client: "apple", outcome: "ready", expected: 3, fetched: 3,
  elapsed_ms: 9500 };

test("a contract heartbeat passes unchanged", () => {
  const d = beat();
  const r = sanitize(d);
  assert.ok(r.ok);
  assert.deepEqual(r.data, { ...NO_AUDIO, ...d });
});

test("audio records pass whole or not at all", () => {
  const d = { ...beat(), audio_jobs: [JOB], audio_deliveries: [DELIVERY], audio_queue: 2, audio_dropped: 0 };
  let r = sanitize(d);
  assert.ok(r.ok);
  assert.deepEqual(r.data, d);
  const { vm_samples, ...short } = JOB;
  d.audio_jobs = [short, { ...JOB, clips: 1.5 }, { ...JOB, clips: true }, { ...JOB, clips: "3" }, { ...JOB, game: "chess" },
    { ...JOB, at: "yesterday" }, { ...JOB, seq: 2, title: "Secret", game_id: "g1", error: "x" }] as any;
  d.audio_deliveries = [{ ...DELIVERY, client: "Jo's iPad" }, { ...DELIVERY, token: "abc" }] as any;
  r = sanitize(d);
  assert.ok(r.ok);
  assert.deepEqual(r.data.audio_jobs, [{ ...JOB, seq: 2 }]);
  assert.deepEqual(r.data.audio_deliveries, [DELIVERY]);
});

test("a heartbeat full of audio and events fits; a marker keeps no audio", () => {
  const n = Number.MAX_SAFE_INTEGER, many = (o: object) => Array.from({ length: 9 }, (_, i) =>
    Object.fromEntries(Object.entries(o).map(([k, v]) => [k, k === "seq" ? i + 1 : typeof v === "number" ? n : v])));
  const d = { ...beat(), audio_jobs: many(JOB), audio_deliveries: many(DELIVERY), audio_queue: 0, audio_dropped: 0,
    events: Array.from({ length: 20 }, () => ({ at: "2026-12-27T12:00:00Z", kind: "error", detail: "x".repeat(120) })) };
  const r = sanitize(d);
  assert.ok(r.ok);
  assert.ok(bytes(r.data) < DATA_MAX_BYTES);
  assert.deepEqual((r.data.audio_jobs as any[]).map((j) => j.seq), [2, 3, 4, 5, 6, 7, 8, 9]);      // at most 8
  const m = sanitize({ ...d, reason: "stats_off" });
  assert.ok(m.ok);
  assert.deepEqual(Object.keys(m.data).sort(), ["reason", "sent_at", "seq", "stats_gen"]);
});

test("unknown and nested extra fields are dropped; wrong types become null", () => {
  const d = beat();
  d.secret = "x";
  d.hub.name = "Living room";                     // display names are not part of the contract
  d.app.buttons.purple = "ok";
  d.system.cpu_temp_c = "hot";
  d.events.push({ at: d.sent_at, kind: "error", detail: "x".repeat(500), extra: 1 });
  const r = sanitize(d);
  assert.ok(r.ok);
  assert.equal("secret" in r.data, false);
  assert.equal("name" in (r.data.hub as object), false);
  assert.equal("purple" in ((r.data.app as any).buttons), false);
  assert.equal((r.data.system as any).cpu_temp_c, null);
  const last = (r.data.events as any[]).at(-1);
  assert.equal(last.detail.length, 120);
  assert.equal("extra" in last, false);
});

test("required fields and bad enums", () => {
  for (const k of ["seq", "sent_at", "reason", "stats_gen"]) {
    const d = beat();
    delete d[k];
    assert.deepEqual(sanitize(d), { ok: false, why: "invalid" }, k);
  }
  const d = beat();
  d.reason = "because";
  assert.equal(sanitize(d).ok, false);
  const e = beat();
  e.sent_at = "2026-12-17 15:05";                // no time zone
  assert.equal(sanitize(e).ok, false);
  assert.equal(sanitize([1, 2]).ok, false);
  assert.equal(sanitize(null).ok, false);
});

test("at most 20 events (the newest), unknown kinds dropped", () => {
  const d = beat();
  d.events = Array.from({ length: 30 }, (_, i) => ({ at: d.sent_at, kind: i === 29 ? "nope" : "error", detail: `e${i}` }));
  const r = sanitize(d);
  assert.ok(r.ok);
  const ev = r.data.events as any[];
  assert.equal(ev.length, 19);                    // the newest 20, minus the one with a bad kind
  assert.equal(ev.at(-1).detail, "e28");
});

test("16 KiB of UTF-8 is the limit", () => {
  const d = beat();
  d.events = Array.from({ length: 20 }, () => ({ at: d.sent_at, kind: "error", detail: "é".repeat(120) }));
  assert.ok(sanitize(d).ok);                      // about 6 KB
  d.hub.version = "x";
  assert.ok(bytes(sanitize(d)) < DATA_MAX_BYTES);
  const big = beat();
  big.hub.boot_id = "x".repeat(20000);            // cut to 120 characters, so it still fits
  assert.ok(sanitize(big).ok);
  assert.deepEqual(sanitize({ ...beat(), pad: "x".repeat(70000) }), { ok: false, why: "size" });
});

test("a stats_off marker keeps no measurements", () => {
  const d = beat();
  d.reason = "stats_off";
  const r = sanitize(d);
  assert.ok(r.ok);
  assert.deepEqual(Object.keys(r.data).sort(), ["reason", "sent_at", "seq", "stats_gen"]);
});

test("opt-out generations: only strictly newer claims change state", () => {
  let st = applyState(undefined, { on: true, gen: 0 }).next;
  assert.deepEqual(st, { on: true, gen: 0 });
  st = applyState(st, { on: false, gen: 1 }).next;
  assert.deepEqual(st, { on: false, gen: 1 });
  // a late heartbeat from generation 0 can't switch it back on
  assert.equal(applyState(st, { on: true, gen: 0 }).changed, false);
  assert.equal(applyState(st, { on: true, gen: 1 }).changed, false);
  assert.equal(admits(st, { reason: "interval", stats_gen: 0 }), false);
  assert.equal(admits(st, { reason: "stats_off", stats_gen: 1 }), true);
  st = applyState(st, { on: true, gen: 2 }).next;
  assert.equal(admits(st, { reason: "interval", stats_gen: 2 }), true);
  assert.equal(admits(st, { reason: "stats_off", stats_gen: 1 }), false);
});

test("ingest answers", () => {
  assert.deepEqual(classify(200, null, 0), { do: "done" });
  assert.deepEqual(classify(202, null, 0), { do: "done" });
  for (const s of [0, 408, 425, 500, 502, 503]) assert.equal(classify(s, null, 0).do, "retry", String(s));
  assert.equal(classify(401, null, 0).do, "auth");
  assert.equal(classify(403, null, 0).do, "auth");
  for (const s of [400, 404, 409, 413, 415, 422]) assert.equal(classify(s, null, 0).do, "reject", String(s));
  const r = classify(429, "120", 0);
  assert.ok(r.do === "retry" && r.after_ms === 120_000);
  const b = [0, 1, 2, 3, 10].map((a) => (classify(503, null, a) as any).after_ms);
  assert.deepEqual(b, [60_000, 120_000, 240_000, 480_000, 1_800_000]);
  assert.equal(retryAfterMs("Wed, 21 Oct 2026 07:28:00 GMT", Date.parse("2026-10-21T07:27:00Z")), 60_000);
  assert.equal(retryAfterMs("soon"), null);
});

test("batches: 50 items or 1 MiB, oldest first", () => {
  const e = (i: number, pad = 0): Envelope => ({ v: 1, id: `id-${i}`, kind: "metrics", hub_id: "h", session: 1,
    order: i, received_at: "2026-12-17T15:05:02.000Z", data: { pad: "x".repeat(pad) } });
  const many = Array.from({ length: 120 }, (_, i) => e(i));
  assert.deepEqual(nextBatch(many).map((x) => x.order), Array.from({ length: 50 }, (_, i) => i));
  assert.equal(nextBatch(many, 7).length, 7);
  const fat = Array.from({ length: 10 }, (_, i) => e(i, 300_000));
  assert.equal(nextBatch(fat).length, 3);
});

test("allowlist", () => {
  assert.equal(allowed(undefined, "abc"), false);
  assert.equal(allowed("", "abc"), false);
  assert.equal(allowed("abc, def", "def"), true);
  assert.equal(allowed("abc", "abcd"), false);
  assert.equal(allowed("*", "anything"), true);
});

test("every fixture matches the contract", () => {
  const files = readdirSync(fixtures).filter((f) => f.endsWith(".json"));
  assert.ok(files.length >= 8, files.join());
  const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
  for (const f of files) {
    const fx = load(f);
    const items: Envelope[] = fx.items ?? [fx];
    assert.ok(items.length >= 1 && items.length <= 50, f);
    let last = 0;
    for (const it of items) {
      assert.equal(it.v, 1, f);
      assert.match(it.id, uuid, f);
      assert.match(it.received_at, /Z$/, f);
      assert.ok(Number.isSafeInteger(it.session) && Number.isSafeInteger(it.order), f);
      if (f.startsWith("transcript")) { assert.ok(it.order > last, `${f}: order`); last = it.order; }
      if (it.kind === "metrics" && !fx.bad) {
        const r = sanitize(it.data);
        assert.ok(r.ok, `${f}: ${JSON.stringify(r)}`);
        assert.deepEqual(r.data, it.data.reason === "stats_off" ? it.data : { ...NO_AUDIO, ...it.data }, `${f}: fixture has fields outside the contract`);
      }
    }
  }
});
