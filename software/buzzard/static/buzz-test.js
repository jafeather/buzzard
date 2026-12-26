// The buzzer test (software/buzzard/fairness.py): a countdown, everyone presses at GO, then who was
// first and how far behind the others were. The TV draws it over the game; /diag uses the words.
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const ms = (n) => (Math.abs(n) < 10 ? n.toFixed(1) : Math.round(n)) + " ms";
const list = (a) => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a.at(-1);

// What the rounds so far say, in one line.
export function verdictText(t) {
  const v = t.verdict, P = Object.fromEntries(t.players.map((p) => [p.id, p]));
  if (v.kind === "slow")
    return `${list(v.slow.map((p) => `${P[p].name} is usually ${ms(P[p].total.late_ms)} behind the others`))}. Swap buttons and test again to see why.`;
  if (v.kind === "even") return "Looks fair: no button keeps coming in late.";
  return `${v.rounds_left} more round${v.rounds_left === 1 ? "" : "s"} to tell if a button is slow`;
}

let box = null, raf = 0, goAt = 0, seen = "", beeped = null, sounded = null, shown = null;

function row(t, p, scale) {
  const right = p.place ? (p.place === 1 ? "FIRST" : "+" + ms(p.behind_ms))
    : p.early_ms != null ? "TOO EARLY" : "no press";
  const sub = p.early_ms != null ? `${ms(p.early_ms)} before GO` : p.place ? `${ms(p.after_go_ms)} after GO` : "";
  const n = p.total;
  return `<div class="bt-row ${p.place === 1 ? "first" : ""} ${p.place ? "" : "none"}" style="--c:${p.color}">
    <div class="bt-place">${p.place || "–"}</div>
    <div class="bt-pic">${p.avatar ? `<img src="${esc(p.avatar)}" alt="">` : ""}</div>
    <div class="bt-name">${esc(p.name)}</div>
    <div class="bt-track"><i style="width:${p.place ? Math.max(1.5, p.behind_ms / scale * 100) : 0}%"></i></div>
    <div class="bt-ms">${right}<small>${sub}</small></div>
    <div class="bt-total">${n.rounds || n.wins ? `${n.wins} win${n.wins === 1 ? "" : "s"}<small>${!n.rounds ? "" : n.behind_ms ? `usually +${ms(n.behind_ms)}` : "usually first"}</small>` : ""}</div></div>`;
}

function results(t) {
  const order = [...t.players].sort((a, b) => (a.place || 9) - (b.place || 9));
  const last = Math.max(0, ...order.map((p) => p.behind_ms || 0)), scale = Math.max(50, last);
  const w = t.players.find((p) => p.id === t.winner);
  const head = w ? `${esc(w.name)} wins!`
    : t.players.some((p) => p.early_ms != null) ? "Too early!" : "Nobody pressed";
  return `<div class="bt-top">Buzzer test · round ${t.round}</div>
    <div class="bt-head">${head}</div>
    <div class="bt-rows"><div class="bt-cols"><span>Behind first place</span><span>All rounds</span></div>
      ${order.map((p) => row(t, p, scale)).join("")}</div>
    <div class="bt-verdict ${t.verdict.kind}">${esc(verdictText(t))}</div>
    <div class="bt-foot">Host button: next round</div>`;
}

const ready = (t) => `<div class="bt-top">Buzzer test</div>
  <div class="bt-head">Are the buzzers fair?</div>
  <div class="bt-how">The TV counts down 3, 2, 1. Press your button when it says <b>GO!</b><br>
    You'll see who was first, and how many thousandths of a second behind everyone else was.</div>
  <div class="bt-dots">${t.players.map((p) => `<span style="--c:${p.color}">${esc(p.name)}</span>`).join("")}</div>
  <div class="bt-verdict">Press the host button to start the countdown</div>`;

// seen: the round being drawn; shown: the number on screen (0 = GO).
// Draw the test on the TV, or take it away (t = undefined). sound: {tone, SOUNDS} from sounds.js.
export function showBuzzTest(t, sound) {
  cancelAnimationFrame(raf);
  if (!t) { box?.remove(); box = null; seen = ""; return; }
  if (!box) {
    box = document.createElement("div");
    box.id = "buzz-test";
    document.body.appendChild(box);
    sounded = t.phase === "result" ? String(t.round) : null;     // opened on an old result: no sound for it
  }
  // The hub's clock and this screen's may differ: go by how long is left, once per round.
  const key = String(t.round);
  if (key !== seen) { seen = key; beeped = shown = null; if (t.phase !== "result") sounded = null; goAt = performance.now() + ((t.go_at || t.now) - t.now) * 1000; }
  if (t.phase === "ready") { box.innerHTML = ready(t); return; }
  if (t.phase === "result" && sounded !== key) {
    sounded = key;
    if (t.winner) sound.SOUNDS.buzz(t.winner); else sound.SOUNDS.early();
  }
  const big = (text, under) => {
    box.innerHTML = `<div class="bt-top">Buzzer test · round ${t.round}</div><div class="bt-count">${text}</div>
      <div class="bt-verdict">${under}</div>`;
  };
  const draw = () => {
    const left = (goAt - performance.now()) / 1000, n = Math.min(t.count_s, Math.ceil(left));
    if (t.phase === "result" || left <= 0) {
      if (left > -0.5 && beeped !== 0 && t.phase !== "result") { beeped = 0; sound.tone(1320, 0, 0.35, { type: "triangle", gain: 0.3 }); }
      if (t.phase === "result") { shown = null; box.innerHTML = results(t); }
      else if (shown !== 0) { shown = 0; big("GO!", "Press your button!"); }     // the results wait until everyone's in
      return;
    }
    if (n !== beeped) { beeped = n; sound.tone(660, 0, 0.12, { type: "triangle", gain: 0.25 }); }
    if (n !== shown) {
      shown = n;
      big(n, "Wait for GO!");
    }
    raf = requestAnimationFrame(draw);
  };
  draw();
}
