// How a hub proves who it is. Each hub makes its own Ed25519 key pair; the private key never
// leaves the Pi. The first time a hub id is seen, the owner's enrollment token must come with it
// and the public key is pinned; after that only that key's signatures are accepted. Presenting the
// enrollment token again replaces the key (a reinstalled hub).
//
// Signed text:  buzzard-relay-v1\n<METHOD>\n<path>\n<unix seconds>\n<sha256 hex of the body>
// Headers:      X-Buzzard-Hub, X-Buzzard-Key, X-Buzzard-Time, X-Buzzard-Sig [, X-Buzzard-Enroll]
import type { Env } from "./index";

export const HUB_ID = /^[a-z0-9]{4,32}$/;
const MAX_SKEW_S = 300;

export function b64urlDecode(s: string): Uint8Array {
  const b = atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4));
  return Uint8Array.from(b, (c) => c.charCodeAt(0));
}

async function sha256hex(text: string): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((x) => x.toString(16).padStart(2, "0")).join("");
}

export function sameSecret(a: string, b: string): boolean {
  const x = new TextEncoder().encode(a), y = new TextEncoder().encode(b);
  if (x.length !== y.length || x.length === 0) return false;
  return crypto.subtle.timingSafeEqual(x, y);
}

export type HubAuth = { ok: true; hubId: string } | { ok: false; status: number; error: string };

export async function verifyHub(req: Request, env: Env, body: string): Promise<HubAuth> {
  const h = (k: string) => req.headers.get(k) || "";
  const hubId = h("x-buzzard-hub"), key = h("x-buzzard-key"), time = h("x-buzzard-time"), sig = h("x-buzzard-sig");
  if (!HUB_ID.test(hubId) || !key || !time || !sig) return { ok: false, status: 400, error: "missing hub headers" };
  if (Math.abs(Date.now() / 1000 - Number(time)) > MAX_SKEW_S || !/^\d+$/.test(time))
    return { ok: false, status: 401, error: "clock skew: check the hub's time" };

  const stub = env.HUB.get(env.HUB.idFromName(hubId));
  const pinned = await stub.getKey();
  if (pinned !== key) {
    // New hub, or a new key for a known hub: only the owner's enrollment token allows that.
    if (!env.ENROLL_TOKEN || !sameSecret(h("x-buzzard-enroll"), env.ENROLL_TOKEN))
      return { ok: false, status: 403, error: pinned ? "key changed: enrollment token needed" : "unknown hub: enrollment token needed" };
  }
  const url = new URL(req.url);
  const text = `buzzard-relay-v1\n${req.method}\n${url.pathname}\n${time}\n${await sha256hex(body)}`;
  let good = false;
  try {
    const raw = b64urlDecode(key);
    if (raw.length !== 32) return { ok: false, status: 400, error: "bad key" };
    const k = await crypto.subtle.importKey("raw", raw, { name: "Ed25519" }, false, ["verify"]);
    good = await crypto.subtle.verify("Ed25519", k, b64urlDecode(sig), new TextEncoder().encode(text));
  } catch {
    good = false;
  }
  if (!good) return { ok: false, status: 401, error: "bad signature" };
  if (pinned !== key) await stub.setKey(key);
  return { ok: true, hubId };
}
