// The quiz ladder's TV screens: one question with four answers, the lifeline menu and the final
// screen. tv.html shows them in its overlay (docs/tv-protocol.md has the fields of game.ladder).
import { esc, asset } from "/static/shared.js";

export const money = (n) => "$" + n.toLocaleString();
const PLAYER = { A: ["red", "#d32f2f"], B: ["blue", "#1976d2"], C: ["green", "#2e8b37"], D: ["yellow", "#fdd835"] };
const LIFELINES = [["fifty_fifty", "50:50"], ["ask_family", "Ask the family"], ["swap", "New question"]];
const seatOf = (g) => g.players.find((p) => p.id === g.ladder.seat);
const key = (c) => `<span class="key" style="background:${PLAYER[c][1]};color:${c === "D" ? "#2b142a" : "#fff"}">${PLAYER[c][0]}</span>`;
const usable = (L, k) => L.lifelines[k] && (k !== "swap" || L.can_swap);

// The title screen's words for this kind of game.
export function titleWords(g) {
  const p = g.players.find((x) => x.joined);
  return { in: "IN THE HOT SEAT", out: p ? "press to take over" : "press to play",
    top: `${g.ladder.levels} questions · 3 lifelines · climb to $1,000,000`,
    hint: p ? `${esc(p.name)} plays, everyone else can help when asked` : "Who's playing? Press your button to take the hot seat" };
}

function ladderHtml(L, done) {
  return `<div class="money">${L.prizes.map((v, i) => {
    const n = i + 1, safe = L.safe.includes(n);
    const cls = n <= L.won ? "won" : n === L.level && !done ? "now" : safe ? "safe" : "";
    return `<div class="r ${cls}"><span>${n}</span><span>${money(v)}${safe ? "<small>SAFE</small>" : ""}</span></div>`;
  }).join("")}</div>`;
}

function answerHtml(g, c, i) {
  const L = g.ladder, over = g.phase === "result";
  let cls = c.text.length > 24 ? " long" : c.text.length > 15 ? " mid" : "", mark = "";
  if (i >= L.shown) cls += " off";
  else if (g.phase === "question" && i === L.shown - 1) cls += " new";
  if (over && c.id === L.correct) { cls += " right"; mark = "✓"; }
  else if (over && c.id === L.selected && L.outcome === "wrong") { cls += " sel"; mark = "✗"; }
  else if (c.gone) cls += " gone";
  else if (c.id === L.selected && !over) cls += " sel" + (g.phase === "locked" ? " hold" : "");
  else if (over || L.selected) cls += " dim";
  return `<div class="an ${c.id}${cls}" style="background:${c.color}"><b>${c.id}</b><span class="tx">${esc(c.text)}</span>${mark ? `<span class="mk">${mark}</span>` : ""}</div>`;
}

function footHtml(g) {
  const L = g.ladder, p = seatOf(g), who = p ? esc(p.name) : "You";
  if (g.phase === "question") return "";
  if (g.phase === "locked") return `${L.selected}, final answer…`;
  if (g.phase === "result") {
    const next = "Press any button to go on";
    if (L.outcome === "right") return L.won === L.levels ? next : "Press any button for the next question";
    const why = { wrong: L.take_home ? `Back to the safe level: ${money(L.take_home)}.` : "No safe level reached yet: $0.",
      timeout: `Time's up! ${who} keep${p ? "s" : ""} ${money(L.take_home)}.`,
      walked: `${who} walk${p ? "s" : ""} away with ${money(L.take_home)}.` }[L.outcome];
    return `${why} ${next}`;
  }
  const secs = g.deadline ? `<span class="secs" id="lad-secs"></span>` : "";
  if (L.family) return `Ask the family! ${L.selected ? `Press ${key(L.selected)} again to lock it in` : "Talk it over, then press a color"} ${secs}`;
  if (L.selected) return `<span>Final answer? Press ${key(L.selected)} again to lock it in, or change your mind</span>${secs}`;
  if (L.choices.some((c) => c.gone)) return `Two wrong answers are gone${secs}`;
  return `<span>Press the color of your answer · host button for lifelines</span>${secs}`;
}

function menuHtml(g) {
  const L = g.ladder, used = "Already used";
  const item = (id, title, text, on) => `<div class="an ${id}${on ? "" : " dim"}" style="background:${PLAYER[id][1]}"><b>${id}</b><span class="tx">${title}<small>${text}</small></span></div>`;
  return `<div class="lad-menu"><h2>Need a hand?</h2><div class="as">
    ${item("A", "50:50", L.lifelines.fifty_fifty ? "Take away two wrong answers" : used, usable(L, "fifty_fifty"))}
    ${item("B", "Ask the family", L.lifelines.ask_family ? "45 seconds to talk it over" : used, usable(L, "ask_family"))}
    ${item("C", "New question", !L.lifelines.swap ? used : L.can_swap ? "A different one, same level" : "None left at this level", usable(L, "swap"))}
    ${item("D", L.walk_armed ? "Really walk away?" : "Walk away", L.walk_armed ? "Press yellow again to go home" : `Go home with ${money(L.banked)}`, true)}
    </div><div class="back">Press the host button to go back</div></div>`;
}

function doneHtml(g, leaderboard) {
  const L = g.ladder, p = seatOf(g), left = Object.values(L.lifelines).filter(Boolean).length;
  const how = { right: "all the way to the top", wrong: `missed question ${L.level}`, timeout: `ran out of time on question ${L.level}`,
    walked: `walked away on question ${L.level}` }[L.outcome];
  const rows = leaderboard.slice(0, 4).map((r) => `<tr${p && r.name.toLowerCase() === p.name.toLowerCase() ? ' style="color:var(--gold)"' : ""}>
    <td>${r.avatar ? `<img src="${esc(r.avatar)}" alt="">` : ""}${esc(r.name)}</td><td>${money(r.best)}</td><td>${r.games}</td></tr>`).join("");
  return `<img class="mascot" style="height:${rows ? 20 : 27}vh" src="${asset("mascot")}" alt="">
    <div class="ov-top" style="margin:1vh 0 0">${p ? esc(p.name) + " goes" : "You go"} home with</div>
    <div class="lad-prize">${money(L.take_home)}</div>
    <div class="lad-line">${L.won} right · ${how} · ${left} lifeline${left === 1 ? "" : "s"} left</div>
    ${rows ? `<table class="lb"><tr><th>All-time</th><th>Best</th><th>Climbs</th></tr>${rows}</table>` : ""}
    <div class="lad-line" style="color:var(--cream);margin-top:2.5vh">Next up? Press your color to take the hot seat</div>`;
}

// {key, cls, html} for tv.html's overlay, once the game has started.
export function ladderScreen(g, leaderboard) {
  const L = g.ladder;
  if (g.phase === "done") return { key: "done", cls: " done", html: doneHtml(g, leaderboard) };
  const p = seatOf(g), note = g.phase === "result" && L.note;
  return { key: "lad" + L.asked, cls: " lad", html: `<div class="play">
      <div class="lls">${LIFELINES.map(([k, t]) => `<div class="ll${usable(L, k) ? "" : " x"}">${t}</div>`).join("")}
        ${p ? `<div class="seat">${p.avatar ? `<img src="${esc(p.avatar)}" alt="" style="border-color:${p.color}">` : `<i style="background:${p.color}"></i>`}<span>${esc(p.name)}</span></div>` : ""}</div>
      <div class="q${L.question.length > 90 || (note && L.question.length > 60) ? " long" : ""}${note ? " noted" : ""}"><div>${esc(L.question)}</div>${note ? `<div class="note">${esc(L.note)}</div>` : ""}</div>
      <div class="as">${L.choices.map((c, i) => answerHtml(g, c, i)).join("")}</div>
      <div class="foot">${footHtml(g)}</div></div>${ladderHtml(L)}
      ${g.deadline ? `<div class="bar" id="lad-bar"></div>` : ""}${L.menu ? menuHtml(g) : ""}` };
}

// The countdown (question timer, or the family talking). Returns false when it's over.
export function ladderClock(g) {
  const bar = document.getElementById("lad-bar"), secs = document.getElementById("lad-secs");
  const left = Math.max(0, g.deadline - Date.now() / 1000);
  if (bar) bar.style.width = `${Math.min(100, (left / g.ladder.deadline_s) * 100)}%`;
  if (secs) secs.textContent = Math.ceil(left);
  return !!(bar || secs) && left > 0;
}
