// One Durable Object for link codes and linked assistants (strongly consistent, unlike KV).
//   code  -> hub (one-time, 10 minutes): typed on the sign-in page to link an assistant
//   link  -> {name, client, hubs[], current}: one linked assistant; it may reach several hubs
//   hub   -> link ids: what the host page lists under Cloud AI
import { DurableObject } from "cloudflare:workers";
import type { Env } from "./index";

const ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";   // no 0/O, 1/I/L
const CODE_LEN = 8;                                    // ~40 bits
const CODE_TTL_MS = 10 * 60_000;
const TRIES = 10, TRY_WINDOW_MS = 10 * 60_000;         // per IP address

type Code = { hubId: string; label: string; expires: number };
export type HubRef = { id: string; label: string };
export type LinkRecord = { id: string; name: string; client: string; hubs: HubRef[]; current: string; linked_at: number };

export function normalizeCode(s: string): string {
  return s.toUpperCase().replace(/[^A-Z0-9]/g, "");
}

export class Registry extends DurableObject<Env> {
  // --- link codes ---------------------------------------------------------------------------
  async createCode(hubId: string, label = ""): Promise<{ code: string; expires: number }> {
    const old = await this.ctx.storage.get<string>(`hubcode:${hubId}`);
    if (old) await this.ctx.storage.delete(`code:${old}`);        // one live code per hub
    const bytes = crypto.getRandomValues(new Uint8Array(CODE_LEN));
    const code = [...bytes].map((b) => ALPHABET[b % ALPHABET.length]).join("");
    const expires = Date.now() + CODE_TTL_MS;
    await this.ctx.storage.put({ [`code:${code}`]: { hubId, label: label.slice(0, 40), expires } satisfies Code, [`hubcode:${hubId}`]: code });
    await this.cleanupSoon();
    return { code: `${code.slice(0, 4)}-${code.slice(4)}`, expires };
  }

  /** Use codes once (one per hub). Returns the hubs, or why not. All-or-nothing. */
  async redeem(inputs: string[], ip: string): Promise<{ hubs?: HubRef[]; error?: string }> {
    const now = Date.now();
    const tk = `tries:${ip}`;
    const tries = ((await this.ctx.storage.get<number[]>(tk)) || []).filter((t) => now - t < TRY_WINDOW_MS);
    if (tries.length >= TRIES) return { error: "Too many tries. Wait 10 minutes, then get new codes from the host page." };
    const codes = [...new Set(inputs.map(normalizeCode).filter(Boolean))];
    if (!codes.length) return { error: "Type the code from your host page." };
    const found: [string, Code][] = [];
    for (const code of codes) {
      const rec = code.length === CODE_LEN ? await this.ctx.storage.get<Code>(`code:${code}`) : undefined;
      if (!rec || rec.expires < now) {
        tries.push(now);
        await this.ctx.storage.put(tk, tries);
        return { error: `The code ${code.slice(0, 4)}-${code.slice(4)} isn't valid (codes work once, for 10 minutes). Get a new one from that hub's host page.` };
      }
      found.push([code, rec]);
    }
    for (const [code, rec] of found) await this.ctx.storage.delete([`code:${code}`, `hubcode:${rec.hubId}`]);
    const hubs: HubRef[] = [];
    for (const [, rec] of found) if (!hubs.some((h) => h.id === rec.hubId)) hubs.push({ id: rec.hubId, label: rec.label || `Buzzard ${rec.hubId.slice(0, 4)}` });
    return { hubs };
  }

  // --- linked assistants -----------------------------------------------------------------------
  async createLink(rec: LinkRecord): Promise<void> {
    await this.ctx.storage.put(`link:${rec.id}`, rec);
    for (const h of rec.hubs) await this.addHubLink(h.id, rec.id);
  }

  private async addHubLink(hubId: string, linkId: string): Promise<void> {
    const ids = (await this.ctx.storage.get<string[]>(`hublinks:${hubId}`)) || [];
    if (!ids.includes(linkId)) await this.ctx.storage.put(`hublinks:${hubId}`, [...ids, linkId]);
  }

  async getLink(id: string): Promise<LinkRecord | null> {
    return (await this.ctx.storage.get<LinkRecord>(`link:${id}`)) ?? null;
  }

  /** Links made before multi-hub support carried the hub in the token itself. */
  async adoptLegacy(rec: LinkRecord): Promise<LinkRecord> {
    const existing = await this.getLink(rec.id);
    if (existing) return existing;
    await this.createLink(rec);
    return rec;
  }

  async setCurrent(id: string, hubId: string): Promise<LinkRecord | null> {
    const rec = await this.getLink(id);
    if (!rec || !rec.hubs.some((h) => h.id === hubId)) return null;
    rec.current = hubId;
    await this.ctx.storage.put(`link:${id}`, rec);
    return rec;
  }

  async linksForHub(hubId: string): Promise<LinkRecord[]> {
    const ids = (await this.ctx.storage.get<string[]>(`hublinks:${hubId}`)) || [];
    const out: LinkRecord[] = [];
    for (const id of ids) { const r = await this.getLink(id); if (r && r.hubs.some((h) => h.id === hubId)) out.push(r); }
    return out;
  }

  /** A hub removes a link: it loses access to that hub. Returns the hubs it still has. */
  async removeHub(linkId: string, hubId: string): Promise<{ found: boolean; remaining: number }> {
    const rec = await this.getLink(linkId);
    const ids = ((await this.ctx.storage.get<string[]>(`hublinks:${hubId}`)) || []).filter((x) => x !== linkId);
    await this.ctx.storage.put(`hublinks:${hubId}`, ids);
    if (!rec || !rec.hubs.some((h) => h.id === hubId)) return { found: false, remaining: rec ? rec.hubs.length : 0 };
    rec.hubs = rec.hubs.filter((h) => h.id !== hubId);
    if (rec.current === hubId) rec.current = rec.hubs[0]?.id || "";
    if (rec.hubs.length) await this.ctx.storage.put(`link:${linkId}`, rec);
    else await this.ctx.storage.delete(`link:${linkId}`);
    return { found: true, remaining: rec.hubs.length };
  }

  // --- housekeeping -----------------------------------------------------------------------------
  private async cleanupSoon(): Promise<void> {
    if (!(await this.ctx.storage.getAlarm())) await this.ctx.storage.setAlarm(Date.now() + CODE_TTL_MS + 60_000);
  }

  async alarm(): Promise<void> {
    const now = Date.now();
    const codes = await this.ctx.storage.list<Code>({ prefix: "code:" });
    for (const [k, v] of codes) if (v.expires < now) await this.ctx.storage.delete(k);
    const tries = await this.ctx.storage.list<number[]>({ prefix: "tries:" });
    for (const [k, v] of tries) if (!v.some((t) => now - t < TRY_WINDOW_MS)) await this.ctx.storage.delete(k);
    if (codes.size || tries.size) await this.ctx.storage.setAlarm(now + CODE_TTL_MS);
  }
}
