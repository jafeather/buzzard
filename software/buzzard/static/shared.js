// --- themes (software/buzzard/themes.py, docs/themes.md) -----------------------------------
// The hub says which theme is showing (state.theme). A page applies it once: the theme's CSS on
// top of /static/theme.css, its pictures (asset("mascot") etc.) and its effects module
// (start({page, theme}) and optional sounds). If the theme changes later (Dec 1st, or the host picks
// another), the page reloads so everything switches cleanly.
let ASSETS = { stage: "/static/img/stage.jpg", mascot: "/static/img/mascot.webp", logo: "/static/img/logo.webp" };
let themeId = null, resolveTheme;
const themeModule = new Promise((r) => (resolveTheme = r));
export const asset = (k) => ASSETS[k];
export const themeReady = () => themeModule;       // resolves with the theme's effects module (or null)
export function applyTheme(t) {
  if (!t) return;
  if (themeId && t.id !== themeId) return location.reload();
  // The line under the title screen's logo (a birthday's has names, so it can change by itself).
  document.documentElement.style.setProperty("--banner", t.banner ? JSON.stringify(t.banner.replace(/[\\\n]/g, " ")) : "none");
  if (themeId) return;
  themeId = t.id;
  ASSETS = { ...ASSETS, ...(t.assets || {}) };
  const root = document.documentElement;
  root.dataset.theme = t.id;
  root.style.setProperty("--stage", `url("${ASSETS.stage}")`);
  if (t.css) {
    const link = document.createElement("link");
    link.rel = "stylesheet"; link.href = t.css; link.id = "theme-css";
    document.head.appendChild(link);
  }
  document.querySelectorAll("img[data-asset]").forEach((img) => { img.src = asset(img.dataset.asset); });
  if (!t.js) return resolveTheme(null);
  import(t.js).then((m) => {
    try { m.start && m.start({ page: document.body.dataset.page || "", theme: t }); } catch (e) { console.warn("theme effects:", e); }
    resolveTheme(m);
  }).catch((e) => { console.warn("theme module:", e); resolveTheme(null); });
}
// Pages without a live connection (Connect, /diag) ask once.
export async function loadTheme() {
  try { applyTheme((await (await fetch("/api/themes")).json()).active); } catch { /* classic */ }
}

// Live connection to the Buzzard server. Calls onState(state) on every change.
export function connect(onState) {
  let ws, boot = null;
  const open = () => {
    ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws?page=${encodeURIComponent(document.body.dataset.page || "")}`);
    ws.onmessage = (e) => {
      const s = JSON.parse(e.data);
      // The app restarted (an update): reload so this screen runs the new page too.
      if (boot && s.boot && s.boot !== boot) return location.reload();
      boot = boot || s.boot;
      applyTheme(s.theme);
      onState(s);
    };
    ws.onclose = () => setTimeout(open, 1000);
  };
  open();
  return {
    press: (b) => ws && ws.readyState === 1 && ws.send(JSON.stringify({ press: b })),
  };
}

export async function act(action, extra = {}) {
  const r = await fetch("/api/action", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, ...extra }),
  });
  if (!r.ok) alert((await r.json()).detail || "Error");
  return r.ok;
}

export const esc = (s) =>
  String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export const BUTTONS = [
  { id: "H", label: "Host", color: "#9e9e9e", key: "h" },
  { id: "R", label: "Red", color: "#e53935", key: "r" },
  { id: "G", label: "Green", color: "#43a047", key: "g" },
  { id: "B", label: "Blue", color: "#1e88e5", key: "b" },
  { id: "Y", label: "Yellow", color: "#fdd835", key: "y" },
];

// Copy to the clipboard. navigator.clipboard only exists on HTTPS (or localhost) pages, so on
// http://buzzard.local it's missing: fall back to the older copy command, which still works from a
// button press. If both fail, select `selectEl`'s text so ⌘C / Ctrl+C copies it. Resolves true if copied.
export async function copyText(text, selectEl = null) {
  try {
    if (window.isSecureContext && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch { /* try the fallback */ }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;";
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  ta.setSelectionRange(0, text.length);           // iOS Safari
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  ta.remove();
  if (!ok && selectEl) {
    const r = document.createRange();
    r.selectNodeContents(selectEl);
    getSelection().removeAllRanges();
    getSelection().addRange(r);
  }
  return ok;
}

// Show "Copied" (or how to copy by hand) on a copy button for a moment.
export async function copyButton(btn, text, selectEl = null) {
  const label = btn.dataset.label || (btn.dataset.label = btn.textContent);
  const ok = await copyText(text, selectEl);
  btn.textContent = ok ? "Copied" : (/Mac|iPhone|iPad/.test(navigator.platform) ? "Press ⌘C" : "Press Ctrl+C");
  clearTimeout(btn._t);
  btn._t = setTimeout(() => (btn.textContent = label), ok ? 1500 : 4000);
  return ok;
}
window.copyButton = copyButton;                   // for pages with classic scripts (connect.html)
