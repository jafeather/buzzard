// Live connection to the Buzzard server. Calls onState(state) on every change.
export function connect(onState) {
  let ws, boot = null;
  const open = () => {
    ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
    ws.onmessage = (e) => {
      const s = JSON.parse(e.data);
      // The app restarted (an update): reload so this screen runs the new page too.
      if (boot && s.boot && s.boot !== boot) return location.reload();
      boot = boot || s.boot;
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
