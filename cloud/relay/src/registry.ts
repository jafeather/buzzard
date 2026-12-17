// One Durable Object for link codes (strongly consistent, unlike KV): the code a person types
// on the sign-in page to link an assistant to the hub whose host page showed it.
import { DurableObject } from "cloudflare:workers";
import type { Env } from "./index";

const ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";   // no 0/O, 1/I/L
const CODE_LEN = 8;                                    // ~40 bits
const CODE_TTL_MS = 10 * 60_000;
const TRIES = 10, TRY_WINDOW_MS = 10 * 60_000;         // per IP address

type Code = { hubId: string; expires: number };

export function normalizeCode(s: string): string {
  return s.toUpperCase().replace(/[^A-Z0-9]/g, "");
}

export class Registry extends DurableObject<Env> {
  async createCode(hubId: string): Promise<{ code: string; expires: number }> {
    const old = await this.ctx.storage.get<string>(`hub:${hubId}`);
    if (old) await this.ctx.storage.delete(`code:${old}`);        // one live code per hub
    const bytes = crypto.getRandomValues(new Uint8Array(CODE_LEN));
    const code = [...bytes].map((b) => ALPHABET[b % ALPHABET.length]).join("");
    const expires = Date.now() + CODE_TTL_MS;
    await this.ctx.storage.put({ [`code:${code}`]: { hubId, expires } satisfies Code, [`hub:${hubId}`]: code });
    await this.cleanupSoon();
    return { code: `${code.slice(0, 4)}-${code.slice(4)}`, expires };
  }

  /** Use a code once. Returns the hub id, or why not. */
  async redeem(input: string, ip: string): Promise<{ hubId?: string; error?: string }> {
    const now = Date.now();
    const tk = `tries:${ip}`;
    const tries = ((await this.ctx.storage.get<number[]>(tk)) || []).filter((t) => now - t < TRY_WINDOW_MS);
    if (tries.length >= TRIES) return { error: "Too many tries. Wait 10 minutes, then get a new code from the host page." };
    const code = normalizeCode(input);
    const rec = code.length === CODE_LEN ? await this.ctx.storage.get<Code>(`code:${code}`) : undefined;
    if (!rec || rec.expires < now) {
      tries.push(now);
      await this.ctx.storage.put(tk, tries);
      return { error: "That code isn't valid (codes work once, for 10 minutes). Get a new one from the host page." };
    }
    await this.ctx.storage.delete([`code:${code}`, `hub:${rec.hubId}`]);
    return { hubId: rec.hubId };
  }

  private async cleanupSoon(): Promise<void> {
    if (!(await this.ctx.storage.getAlarm())) await this.ctx.storage.setAlarm(Date.now() + CODE_TTL_MS + 60_000);
  }

  async alarm(): Promise<void> {
    const now = Date.now();
    const codes = await this.ctx.storage.list<Code>({ prefix: "code:" });
    for (const [k, v] of codes) if (v.expires < now) await this.ctx.storage.delete([k, `hub:${v.hubId}`]);
    const tries = await this.ctx.storage.list<number[]>({ prefix: "tries:" });
    for (const [k, v] of tries) if (!v.some((t) => now - t < TRY_WINDOW_MS)) await this.ctx.storage.delete(k);
    if (codes.size || tries.size) await this.ctx.storage.setAlarm(now + CODE_TTL_MS);
  }
}
