// --- themes (software/buzzard/themes.py, docs/themes.md) -----------------------------------
// The hub says which theme is showing (state.theme). A page applies it once: the theme's CSS on
// top of /static/theme.css, its pictures (asset("mascot") etc.) and its effects module
// (start({page}) and optional sounds). If the theme changes later (Dec 1st, or the host picks
// another), the page reloads so everything switches cleanly.
let ASSETS = { stage: "/static/img/stage.jpg", mascot: "/static/img/mascot.webp", logo: "/static/img/logo.webp" };
let themeId = null, resolveTheme;
const themeModule = new Promise((r) => (resolveTheme = r));
export const asset = (k) => ASSETS[k];
export const themeReady = () => themeModule;       // resolves with the theme's effects module (or null)
export function applyTheme(t) {
  if (!t) return;
  if (themeId && t.id !== themeId) return location.reload();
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
    try { m.start && m.start({ page: document.body.dataset.page || "" }); } catch (e) { console.warn("theme effects:", e); }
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
