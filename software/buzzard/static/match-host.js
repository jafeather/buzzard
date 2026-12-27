// The host page's part of multi-round games (software/buzzard/match.py): the strip with the round and its
// host, "hand the phone over" at the start of each round, and making one from saved boards.
import { act, esc } from "/static/shared.js";
const $ = (id) => document.getElementById(id);
const hosts = (h) => (h && h.name ? `${esc(h.name)} hosts` : "someone without a buzzer hosts");

export function renderMatch(g, games) {
  const box = $("match"), m = g.match;
  box.classList.toggle("hide", !m);
  handOver(g);
  if (!m) { box.dataset.key = ""; return; }
  const title = (id) => games.find((x) => x.id === id)?.title || id;
  const over = g.phase === "done" && !m.last;
  const key = JSON.stringify([m, g.started, over, g.players.map((p) => p.name)]);
  if (box.dataset.key === key) return;                    // don't close a menu that's open
  box.dataset.key = key;
  box.innerHTML = `<div class="up">${esc(m.title)} · Round ${m.round} of ${m.rounds} · ${hosts(m.host)}</div>` +
    (!g.started ? `<div class="row">Host <select id="round-host">${g.players.map((p) =>
        `<option value="${p.id}" ${p.hosting ? "selected" : ""}>${esc(p.name)}</option>`).join("")}
        <option value="none" ${m.host.player ? "" : "selected"}>Someone without a buzzer</option></select>
      ${m.round > 1 ? `<button id="start-over" style="font-size:13px;padding:8px 10px">Start over</button>` : ""}</div>` : "") +
    (over ? `<div class="btns"><button class="go" id="next-round">Next: round ${m.round + 1}, ${hosts(m.next_host)}</button></div>
      <p class="sub">${esc(title(m.plan[m.round].game_id))}. The scores carry on.</p>` : "");
  if ($("round-host")) $("round-host").onchange = (e) => act("round_host", { player: e.target.value });
  if ($("next-round")) $("next-round").onclick = () => act("next_round");
  if ($("start-over")) $("start-over").onclick = () =>
    confirm("Start over from round 1? Every score goes back to 0.") && act("start_over");
}

// This page shows the answers, so when a round has another host, cover it until they have the phone.
// Remembered per tab, so a reload in the middle of a round doesn't ask again.
function handOver(g) {
  const m = g.match, key = m && `${m.round}/${m.host.player || m.host.name}`;
  const seen = sessionStorage.getItem("round-host");
  const need = m && m.round > 1 && seen !== key;
  if (!need) {
    $("hand-over")?.remove();
    if (key !== seen) key ? sessionStorage.setItem("round-host", key) : sessionStorage.removeItem("round-host");
    return;
  }
  const el = $("hand-over") || document.body.appendChild(Object.assign(document.createElement("div"), { id: "hand-over" }));
  if (el.dataset.key === key) return;
  el.dataset.key = key;
  const who = m.host.name ? esc(m.host.name) : "the next host";
  el.innerHTML = `<div class="up">Round ${m.round} of ${m.rounds}</div><div class="big">Hand this phone to ${who}</div>
    <p>The host sees the answers, so everyone who plays this round should close this page on their own phone.</p>
    <button class="gold" id="hand-ok">${m.host.name ? `I'm ${who}` : "I'm the host"}</button>`;
  $("hand-ok").onclick = () => { sessionStorage.setItem("round-host", key); el.remove(); };
}

// --- in the game list ------------------------------------------------------------------------
const roundLine = (r, i) => `Round ${i + 1}: ${r.title ? esc(r.title) : "<i>its board is gone</i>"}${r.host && r.host.toLowerCase() !== "none" ? ` · ${esc(r.host)} hosts` : ""}`;
export const matchMeta = (x) => `Multi-round game · ${x.rounds.length} rounds` + (x.next_round ? ` · goes on with round ${x.next_round}` : "");
export const matchPreview = (x) => `<div class="sub">The scores carry on from round to round. Where no host is named, the players take turns.</div>` +
  x.rounds.map((r, i) => `<div class="pq">${roundLine(r, i)}</div>`).join("") +
  (x.next_round ? `<p class="sub">Left after round ${x.next_round - 1}: Play goes on with round ${x.next_round}.</p>` : "");

// --- making one --------------------------------------------------------------------------------
const MAX_ROUNDS = 4;      // as in match.py

export function newMatch(S, openSheet, closeSheet) {
  const boards = S.games.filter((x) => x.game_type === "jeopardy");
  const people = S.game.players.map((p) => p.name);
  if (boards.length < 2) return alert("A multi-round game needs at least two boards in the list, one for each round.");
  const fresh = [...boards].sort((a, b) => (a.played_at || 0) - (b.played_at || 0));     // not played yet first
  const named = S.game.players.filter((p) => !["Red", "Green", "Blue", "Yellow"].includes(p.name)).length;
  const rounds = [];
  const setCount = (n) => {
    rounds.length = Math.min(n, rounds.length);
    while (rounds.length < n) rounds.push({ game_id: fresh.find((x) => !rounds.some((r) => r.game_id === x.id)).id, host: "" });
  };
  const most = Math.min(MAX_ROUNDS, boards.length);
  setCount(Math.min(named > 1 ? named : MAX_ROUNDS, most));
  let title = "", finals = "each";
  const draw = (err = "") => {
    openSheet(`<h3>New multi-round game</h3><div class="sub">One board for each round. The scores carry on, and each round's host doesn't play in it.</div>
      <div class="row"><input type="text" id="mr-title" maxlength="60" placeholder="Name, like Family night" value="${esc(title)}"></div>
      <div class="row"><span style="flex:1;font-weight:700">How many rounds?</span><div class="seg" id="mr-count">${[2, 3, 4].map((n) =>
        `<button data-count="${n}" class="${n === rounds.length ? "on" : ""}" aria-pressed="${n === rounds.length}" style="min-width:52px;font-size:16px" ${n > most ? "disabled" : ""}>${n}</button>`).join("")}</div></div>
      ${most < MAX_ROUNDS ? `<div class="sub">Each round needs its own board, and there are ${boards.length} in the list.</div>` : ""}` +
      rounds.map((r, i) => `<div class="mr"><b>Round ${i + 1}</b>
        <select data-board="${i}">${boards.map((x) => `<option value="${esc(x.id)}" ${x.id === r.game_id ? "selected" : ""}>${esc(x.title)}${x.played_at ? " (played)" : ""}</option>`).join("")}</select>
        <select data-host="${i}"><option value="">Host: players take turns</option>${people.map((n) => `<option ${n === r.host ? "selected" : ""} value="${esc(n)}">Host: ${esc(n)}</option>`).join("")}
          <option value="none" ${r.host === "none" ? "selected" : ""}>Host: someone without a buzzer</option></select></div>`).join("") +
      `<select id="mr-finals" style="margin-top:12px">${[["each", "Final question: in every round"], ["last", "Final question: only in the last round"], ["none", "No final questions"]]
        .map(([v, t]) => `<option value="${v}" ${v === finals ? "selected" : ""}>${t}</option>`).join("")}</select>
      <div id="mr-err" style="color:var(--coral);font-weight:700;margin-top:8px">${esc(err)}</div>
      <div class="btns" style="margin-top:14px"><button data-close="1">Cancel</button><button class="gold" id="mr-save">Save</button></div>`);
    $("mr-title").oninput = (e) => (title = e.target.value);
    $("mr-finals").onchange = (e) => (finals = e.target.value);
    document.querySelectorAll("[data-board]").forEach((el) => el.onchange = () => (rounds[+el.dataset.board].game_id = el.value));
    document.querySelectorAll("[data-host]").forEach((el) => el.onchange = () => (rounds[+el.dataset.host].host = el.value));
    document.querySelectorAll("[data-count]").forEach((el) => el.onclick = () => { setCount(+el.dataset.count); draw(); });
    $("mr-save").onclick = async () => {
      const game = { game_type: "match", title: title.trim() || "Multi-round game", finals,
        rounds: rounds.map((r) => (r.host ? r : { game_id: r.game_id })) };
      const res = await fetch("/api/games", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ game }) });
      if (res.ok) return closeSheet();
      const d = (await res.json()).detail;
      draw(typeof d === "string" ? d : "Couldn't save it.");
    };
  };
  draw();
}
