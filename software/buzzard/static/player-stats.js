// The player stats (software/buzzard/player_stats.py): everyone side by side, or one player's page.
// The TV draws them over the game; stats.html, the host's page, uses the words and the bars.
import { esc } from "/static/shared.js";

export const plural = (n, one, many = one + "s") => `${n.toLocaleString()} ${n === 1 ? one : many}`;
export const money = (n) => (n < 0 ? "−$" : "$") + Math.abs(n).toLocaleString();
const TYPES = { jeopardy: ["board", "boards"], ladder: ["quiz ladder", "quiz ladders"], match: ["multi-round game", "multi-round games"] };
export const typesText = (s) => Object.entries(s.by_type).map(([t, n]) => plural(n, ...(TYPES[t] || [t]))).join(" · ");
export const day = (t) => new Date(t * 1000).toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" });
export const pic = (p) => `<span class="ps-pic" style="--c:${p.color}">${p.avatar ? `<img src="${esc(p.avatar)}" alt="">` : esc([...p.name][0].toUpperCase())}</span>`;
export const percent = (p) => (p.percent === null ? "–" : p.percent + "%");
const tally = (t) => (t.right + t.wrong ? `${t.right} of ${t.right + t.wrong}` : "–");

// The numbers on a player's page: [value, label, small print].
export function numbers(p) {
  const best = p.best.jeopardy ?? p.best.match;
  return [
    [p.games, p.games === 1 ? "game" : "games", ""],
    [p.wins, p.wins === 1 ? "win" : "wins", p.games ? `${Math.round(100 * p.wins / p.games)}% of games` : ""],
    [percent(p), "right", p.percent === null ? "" : `${p.right} of ${p.right + p.wrong} answers`],
    [p.percent === null ? "–" : p.streak, "right in a row", p.best_streak > p.streak ? `longest: ${p.best_streak}` : p.streak ? "their longest yet!" : ""],
    [best === undefined ? "–" : money(best), "best score", p.best.ladder === undefined ? "" : `quiz ladder: ${money(p.best.ladder)}`],
    [tally(p.daily_doubles), "Daily Doubles right", p.finals.right + p.finals.wrong ? `finals: ${tally(p.finals)}` : ""],
  ];
}

// One list of categories. The bar is the share they got right (top) or wrong (toughest).
export function categories(p, good) {
  const list = good ? p.top_categories : p.worst_categories;
  if (!list.length) return `<p class="ps-none">${p.percent === null ? "Starts with the next game they finish."
    : good ? "None yet: it takes two answers in a category, mostly right." : "None so far. Nice!"}</p>`;
  return list.map((c) => {
    const n = c.right + c.wrong;
    return `<div class="ps-cat ${good ? "good" : "bad"}"><span class="ps-cat-n">${esc(c.name)}</span>
      <span class="ps-cat-v">${good ? `${c.right} of ${n} right` : `${c.wrong} of ${n} wrong`}</span>
      <span class="ps-track"><i style="width:${100 * (good ? c.right : c.wrong) / n}%"></i></span></div>`;
  }).join("");
}

function all(s) {
  const longest = [...s.players].sort((a, b) => b.best_streak - a.best_streak)[0];
  const tiles = [[s.games.toLocaleString(), s.games === 1 ? "game played" : "games played"],
    ...(s.answers ? [[s.answers.toLocaleString(), s.answers === 1 ? "answer given" : "answers given"]] : []),
    ...(longest?.best_streak > 1 ? [[longest.best_streak, `longest streak: ${longest.name}`]] : [])];
  return `<div class="ps-head">Player stats</div>
    <div class="ps-tiles">${tiles.map(([v, l]) => `<div><b>${v}</b> ${esc(l)}</div>`).join("")}</div>
    ${s.players.length ? `<div class="ps-rows">
      <div class="ps-row ps-cols"><span></span><span></span><span></span><span>Wins</span><span>Games</span><span>Right answers</span><span>Streak</span><span>Best at</span></div>
      ${s.players.map((p, i) => `<div class="ps-row" style="--c:${p.color}">
        <span class="ps-rank">${i + 1}</span>${pic(p)}<span class="ps-name">${esc(p.name)}</span>
        <span class="ps-num">${p.wins}</span><span class="ps-num">${p.games}</span>
        <span class="ps-right"><b>${percent(p)}</b><span class="ps-track"><i style="width:${p.percent || 0}%"></i></span></span>
        <span class="ps-num">${p.percent === null ? "–" : p.streak}<small>${p.best_streak ? `best ${p.best_streak}` : ""}</small></span>
        <span class="ps-best">${p.top_categories.length ? esc(p.top_categories[0].name) : "–"}</span></div>`).join("")}</div>`
      : `<p class="ps-none">Finish a game with named players to start the stats.</p>`}
    ${s.players.length && !s.answers ? `<div class="ps-foot">Right answers, streaks and categories start with the next game you finish</div>` : ""}
    ${s.more ? `<div class="ps-foot">and ${plural(s.more, "more player")}</div>` : ""}`;
}

const one = (p) => `<div class="ps-one">
  <div class="ps-me">${pic(p)}<div class="ps-head">${esc(p.name)}</div></div>
  <div class="ps-grid">${numbers(p).map(([v, l, sub]) => `<div class="ps-tile"><b>${v}</b><span>${l}</span><small>${sub}</small></div>`).join("")}</div>
  <div class="ps-lists"><section><h2>Top categories</h2>${categories(p, true)}</section>
    <section><h2>Toughest categories</h2>${categories(p, false)}</section></div></div>`;

// Draw them on the TV, or take them away (s = undefined).
let box = null;
export function showPlayerStats(s) {
  if (!s) { box?.remove(); box = null; return; }
  if (!box) {
    box = document.createElement("div");
    box.id = "player-stats";
    document.body.appendChild(box);
  }
  const html = (s.player && s.players.length ? one(s.players[0]) : all(s)) + `<div class="ps-foot">Host button: back to the game</div>`;
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
}
