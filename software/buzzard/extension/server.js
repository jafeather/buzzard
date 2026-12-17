#!/usr/bin/env node
// Buzzard for Claude Desktop: a tiny bridge between Claude Desktop (MCP over stdio) and the
// Buzzard hub's MCP server on the home network (Streamable HTTP, JSON responses).
// No dependencies: Claude Desktop runs it with its built-in Node.js.
//
// Settings come from the extension's configuration (filled in when downloaded from the hub's
// Connect page): BUZZARD_URL (e.g. https://abcd1234.buzzard.example.com or http://192.168.1.20)
// and BUZZARD_KEY (this computer's AI key from pairing; revoke it on the host page).
"use strict";

const URL_ = (process.env.BUZZARD_URL || "").replace(/\/+$/, "") + "/mcp";
const KEY = process.env.BUZZARD_KEY || "";
const log = (...a) => process.stderr.write(`[buzzard] ${a.join(" ")}\n`);

function reply(obj) { process.stdout.write(JSON.stringify(obj) + "\n"); }

function errorFor(msg, text) {
  if (msg && msg.id !== undefined && msg.id !== null)
    reply({ jsonrpc: "2.0", id: msg.id, error: { code: -32001, message: text } });
}

async function forward(line) {
  let msg;
  try { msg = JSON.parse(line); } catch { return; }
  try {
    const r = await fetch(URL_, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json, text/event-stream",
                 Authorization: "Bearer " + KEY },
      body: line,
      signal: AbortSignal.timeout(30000),
    });
    if (r.status === 202) return;                         // a notification: nothing to send back
    const text = await r.text();
    if (r.status === 401) return errorFor(msg, "The Buzzard hub refused this computer's key. Pair again on the hub's Connect page and reinstall the extension.");
    if (!r.ok) return errorFor(msg, `The Buzzard hub answered ${r.status}: ${text.slice(0, 200)}`);
    if ((r.headers.get("content-type") || "").includes("text/event-stream")) {
      for (const l of text.split("\n")) if (l.startsWith("data:")) process.stdout.write(l.slice(5).trim() + "\n");
    } else if (text.trim()) {
      process.stdout.write(text.trim() + "\n");
    }
  } catch (e) {
    log("request failed:", e && e.message);
    errorFor(msg, `Can't reach the Buzzard hub at ${URL_} (is it on, and is this computer on the same network?). ${e && e.message || ""}`);
  }
}

if (!process.env.BUZZARD_URL || !KEY) log("missing BUZZARD_URL or BUZZARD_KEY in the extension settings");
let buf = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", (chunk) => {
  buf += chunk;
  let i;
  while ((i = buf.indexOf("\n")) >= 0) {
    const line = buf.slice(0, i).trim();
    buf = buf.slice(i + 1);
    if (line) forward(line);
  }
});
process.stdin.on("end", () => process.exit(0));
