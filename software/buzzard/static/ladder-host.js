// The quiz ladder on the host's phone: choose and lock the player's answer, lifelines, fixes.
import { act, esc } from "/static/shared.js";

const money = (n) => "$" + n.toLocaleString();
let peek = null;                // the question (its number) whose answer the host asked to see

export const ladderPhase = (g) => {
  const L = g.ladder;
  if (!g.started) return "Quiz ladder";
  return g.phase === "done" ? "Climb over" : `Question ${L.level} of ${L.levels} · for ${money(L.prize)}`;
};

export function renderLadder(g, box, openCheck) {
  const L = g.ladder, on = g.started, choosing = g.phase === "choosing", over = g.phase === "result";
  const p = g.players.find((x) => x.id === L.seat), fixable = ["result", "done"].includes(g.phase) && ["wrong", "timeout"].includes(L.outcome);
  const show = peek === L.asked || over || g.phase === "done";
  const right = L.choices.find((c) => c.id === L.correct);
  let h = "";
  if (on && g.phase !== "done") {
    h += `<div class="lad-an">${L.choices.map((c) => `<button data-choice="${c.id}" ${choosing && !c.gone ? "" : "disabled"}
      class="${c.gone ? "x" : ""}${c.id === L.selected ? " sel" : ""}" style="background:${c.color};color:${c.id === "D" ? "#2b142a" : "#fff"}"><b>${c.id}</b> ${esc(c.text)}</button>`).join("")}</div>`;
    if (show && right) h += `<div class="lad-right">Right answer: ${right.id}, ${esc(right.text)}</div>`;
    h += `<div class="btns">${over
      ? `<button class="go" data-do="next">${L.outcome === "right" && L.won < L.levels ? "Next question" : "Finish"}</button>`
      : `<button class="go" data-do="lock" ${choosing && L.selected ? "" : "disabled"}>${L.selected ? `Lock in ${L.selected}` : "Pick an answer, then lock it in"}</button>
         <button data-peek="1">${show ? "Hide the answer" : "Show me the answer"}</button>
         <button class="gold" data-walk="1" ${choosing ? "" : "disabled"}>Walk away: ${money(L.banked)}</button>`}
      ${over || show ? `<button data-check="1">Check: sources ↗</button>` : ""}
      ${fixable ? `<button data-fix="1">Count it as right</button>` : ""}</div>`;
    if (!over) h += `<h3 class="lad-h">Lifelines</h3><div class="btns three">
        <button data-life="fifty_fifty" ${choosing && L.lifelines.fifty_fifty ? "" : "disabled"}>50:50</button>
        <button data-life="ask_family" ${choosing && L.lifelines.ask_family ? "" : "disabled"}>Family</button>
        <button data-life="swap" ${choosing && L.can_swap ? "" : "disabled"}>New one</button></div>
      <div class="sub" style="margin-top:10px">${p ? esc(p.name) : "Nobody"} is in the hot seat · a wrong answer takes home ${money(L.safe_amount)}</div>
      <button data-skip="1" style="width:100%;margin-top:8px;font-size:14px;padding:9px" ${L.spare ? "" : "disabled"}>${L.spare
        ? "Bad question? Skip it (no lifeline used)" : "No spare question at this level to skip to"}</button>`;
  } else if (fixable) h += `<div class="btns"><button data-fix="1" style="grid-column:1/-1">Count question ${L.level} as right and go on</button></div>`;
  if (box.dataset.html === h) return;
  box.dataset.html = h; box.innerHTML = h;
  const each = (sel, f) => box.querySelectorAll(sel).forEach((b) => (b.onclick = () => f(b)));
  each("[data-choice]", (b) => act("answer", { choice: b.dataset.choice }));
  each("[data-do]", (b) => act(b.dataset.do));
  each("[data-life]", (b) => act("lifeline", { lifeline: b.dataset.life }));
  each("[data-peek]", () => { peek = peek === L.asked ? null : L.asked; renderLadder(g, box, openCheck); });
  each("[data-walk]", () => confirm(`Walk away with ${money(L.banked)}? That ends the climb.`) && act("walk_away"));
  each("[data-skip]", () => confirm("Throw out this question and ask another at the same level?") && act("skip"));
  each("[data-fix]", () => confirm("Count that answer as right? The climb goes on.") && act("accept_answer"));
  each("[data-check]", () => openCheck({ ...L, clue: L.question, response: right.text }));
}

// Every question of a saved ladder game, for the preview sheet.
export const ladderPreview = (g, refsHtml) => {
  let level = 0;
  return [...g.questions].sort((a, b) => a.level - b.level).map((q) =>
    (q.level !== level ? `<h4>Level ${(level = q.level)}</h4>` : "") + `<div class="pq">${esc(q.question)}<div class="a">${esc(q.correct)}</div>
      <div class="sub">Wrong: ${q.wrong.map(esc).join(" · ")}</div>${q.say ? `<div class="sub">🔊 Read aloud as: ${esc(q.say)}</div>` : ""}${refsHtml(q, false)}</div>`).join("");
};
