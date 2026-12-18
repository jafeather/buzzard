// Deploy the relay to Cloudflare. Run by CI on main (or by hand: `npm run deploy`).
//
// Needs (environment):
//   CLOUDFLARE_API_TOKEN   token with Workers Scripts:Edit, Workers KV Storage:Edit (account) and
//                          Workers Routes:Edit + DNS:Edit on the zone (for the custom domain)
//   CLOUDFLARE_ACCOUNT_ID
//   RELAY_HOST             e.g. relay.buzzard.example.com (kept out of the repo)
//   RELAY_ENROLL_TOKEN     the hubs' enrollment token (Worker secret ENROLL_TOKEN)
// Optional (hub health stats, docs/fleet-metrics.md), set as Worker secrets when present:
//   METRICS_URL, METRICS_ACCESS_CLIENT_ID, METRICS_ACCESS_CLIENT_SECRET,
//   METRICS_HUBS (hub ids allowed to send stats, comma separated, or "*"; unset = none)
//
// It makes the KV namespace the first time, writes wrangler.deploy.jsonc (git-ignored) from
// wrangler.jsonc with the real host name and KV id, deploys, and sets the secret.
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";

const need = (k) => {
  const v = process.env[k];
  if (!v) { console.error(`missing ${k}`); process.exit(2); }
  return v;
};
const token = need("CLOUDFLARE_API_TOKEN"), account = need("CLOUDFLARE_ACCOUNT_ID");
const host = need("RELAY_HOST").replace(/^https?:\/\//, "").replace(/\/.*$/, "");
const enroll = need("RELAY_ENROLL_TOKEN");
if (enroll.length < 24) { console.error("RELAY_ENROLL_TOKEN: use at least 24 random characters"); process.exit(2); }

const api = async (path, init = {}) => {
  const r = await fetch(`https://api.cloudflare.com/client/v4/accounts/${account}${path}`, {
    ...init, headers: { authorization: `Bearer ${token}`, "content-type": "application/json", ...(init.headers || {}) },
  });
  const j = await r.json();
  if (!j.success) throw new Error(`${path}: ${JSON.stringify(j.errors)}`);
  return j.result;
};

const TITLE = "buzzard-relay-oauth";
let kv = (await api("/storage/kv/namespaces?per_page=100")).find((n) => n.title === TITLE);
if (!kv) {
  kv = await api("/storage/kv/namespaces", { method: "POST", body: JSON.stringify({ title: TITLE }) });
  console.log(`created KV namespace ${TITLE}`);
}

const base = JSON.parse(readFileSync("wrangler.jsonc", "utf8").split("\n").filter((l) => !l.trim().startsWith("//")).join("\n"));
const conf = {
  ...base,
  kv_namespaces: [{ binding: "OAUTH_KV", id: kv.id }],
  vars: { ...base.vars, PUBLIC_URL: `https://${host}` },
  routes: [{ pattern: host, custom_domain: true }],
  workers_dev: false,
};
delete conf.$schema;
writeFileSync("wrangler.deploy.jsonc", JSON.stringify(conf, null, 2));

const wrangler = (args, input) => execFileSync("npx", ["wrangler", ...args, "-c", "wrangler.deploy.jsonc"],
  { stdio: [input ? "pipe" : "inherit", "inherit", "inherit"], input });
wrangler(["deploy"]);
wrangler(["secret", "put", "ENROLL_TOKEN"], enroll);
for (const k of ["METRICS_URL", "METRICS_ACCESS_CLIENT_ID", "METRICS_ACCESS_CLIENT_SECRET", "METRICS_HUBS"]) {
  const v = process.env[k];
  if (!v) continue;
  if (k === "METRICS_URL" && !/^https:\/\//.test(v)) { console.error("METRICS_URL must be https://"); process.exit(2); }
  wrangler(["secret", "put", k], v);
}

// A brand-new custom domain needs a minute for its DNS record and certificate.
let health;
for (let i = 0; i < 12; i++) {
  health = await fetch(`https://${host}/health`).then((r) => r.json()).catch((e) => ({ error: String(e) }));
  if (health.ok) break;
  await new Promise((r) => setTimeout(r, 10_000));
}
console.log(`relay at https://${host}/mcp`, health);
