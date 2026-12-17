// Christmas theme effects: falling snow and twinkling string lights on the TV, sleigh-bell sounds.
// Loaded by shared.js applyTheme(): start({page}) runs once; `sounds` replaces the matching
// sound effects in /static/sounds.js.
import { tone, bell, PITCH, SOUNDS } from "/static/sounds.js";

const BULB_COLORS = ["#ff3040", "#ffd23f", "#3ddc84", "#5ab4ff", "#ff8a3d"];

export function start({ page }) {
  if (page !== "tv") return;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  lights();
  snow();
}

function lights() {
  const box = document.createElement("div");
  box.id = "xmas-lights";
  const n = Math.max(14, Math.round(innerWidth / 70));
  // A sagging wire between hooks, drawn once, scaling with the screen.
  const sag = 100 / n;
  let d = "M0 18";
  for (let i = 0; i < n; i++) d += ` Q ${(i + 0.5) * sag} 58 ${(i + 1) * sag} 18`;
  box.innerHTML = `<svg viewBox="0 0 100 100" preserveAspectRatio="none"><path d="${d}" fill="none"
      stroke="#20352c" stroke-width="2.2" vector-effect="non-scaling-stroke"/></svg>`;
  for (let i = 0; i < n; i++) {
    const b = document.createElement("i");
    b.className = "bulb";
    const c = BULB_COLORS[i % BULB_COLORS.length];
    b.style.cssText = `left:${(i + 0.5) * sag}%; top:1.6vh; background:${c}; color:${c};
      --r:${(i % 2 ? 1 : -1) * (6 + (i * 7) % 9)}deg; --d:${(1.8 + ((i * 13) % 10) / 6).toFixed(2)}s;
      --delay:${(-(i * 0.37) % 3).toFixed(2)}s`;
    box.appendChild(b);
  }
  document.body.appendChild(box);
}

function snow() {
  // Light enough for the Pi 4: ~90 flakes on one canvas at ~30 fps, nothing redrawn in between.
  const c = document.createElement("canvas");
  c.id = "xmas-snow";
  document.body.appendChild(c);
  const g = c.getContext("2d");
  let W = 0, H = 0, flakes = [];
  const reset = () => {
    W = c.width = innerWidth; H = c.height = innerHeight;
    const n = Math.round(Math.min(110, (W * H) / 22000));
    flakes = Array.from({ length: n }, () => newFlake(true));
  };
  const newFlake = (anywhere) => ({
    x: Math.random() * W, y: anywhere ? Math.random() * H : -10,
    r: 0.8 + Math.random() * 2.6, v: 18 + Math.random() * 42, drift: Math.random() * Math.PI * 2,
    a: 0.35 + Math.random() * 0.55,
  });
  reset();
  addEventListener("resize", reset);
  let last = performance.now();
  const step = (now) => {
    const dt = Math.min(0.1, (now - last) / 1000);
    if (dt >= 1 / 30) {
      last = now;
      g.clearRect(0, 0, W, H);
      for (const f of flakes) {
        f.y += f.v * dt * (H / 1080);
        f.drift += dt * 0.8;
        f.x += Math.sin(f.drift) * 12 * dt;
        if (f.y > H + 5) Object.assign(f, newFlake(false));
        g.globalAlpha = f.a;
        g.beginPath(); g.arc(f.x, f.y, f.r * (H / 1080) * 1.4, 0, 6.283); g.fillStyle = "#fff"; g.fill();
      }
    }
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// ---- sounds: sleigh bells ------------------------------------------------------------------
function sleigh(start = 0, dur = 0.7, n = 18) {
  for (let i = 0; i < n; i++)
    bell(2600 + Math.random() * 1800, start + Math.random() * dur, 0.18, 0.05);
}
const NOTE = { C5: 523, D5: 587, E5: 659, G5: 784, C6: 1047 };

export const sounds = {
  start: () => { sleigh(0, 0.9, 26); [NOTE.C5, NOTE.E5, NOTE.G5, NOTE.C6].forEach((f, i) => bell(f, 0.15 + i * 0.12, 1.2, 0.1)); },
  open: () => bell(1568, 0, 0.6, 0.1),
  joined: (p) => { bell((PITCH[p] || 784) * 2, 0, 0.8, 0.12); sleigh(0.05, 0.25, 6); },
  buzz: (p) => { SOUNDS.buzz(p); bell((PITCH[p] || 784) * 2, 0.05, 0.6, 0.06); },
  correct: () => { [NOTE.C6, NOTE.E5 * 2, NOTE.G5 * 2, NOTE.C6 * 2].forEach((f, i) => bell(f, i * 0.07, 0.9, 0.1)); sleigh(0.1, 0.5, 12); },
  daily_double: () => { sleigh(0, 1.1, 40); tone(300, 0, 0.6, { type: "triangle", gain: 0.08, slideTo: 1200 });
                        [1568, 2093, 2637].forEach((f, i) => bell(f, 0.6 + i * 0.08, 1, 0.1)); },
  final: () => [NOTE.G5, NOTE.C6, NOTE.E5 * 2].forEach((f, i) => bell(f, i * 0.4, 1.6, 0.14)),
  // The opening of "Jingle Bells" (James Lord Pierpont, 1857: public domain), on bells.
  done: () => {
    const q = 0.2, tune = [["E5", 1], ["E5", 1], ["E5", 2], ["E5", 1], ["E5", 1], ["E5", 2],
                           ["E5", 1], ["G5", 1], ["C5", 1.5], ["D5", 0.5], ["E5", 4]];
    let t = 0;
    for (const [n, len] of tune) { bell(NOTE[n] * 2, t, Math.max(0.5, len * q * 2), 0.13); t += len * q; }
    sleigh(0, t, 50);
  },
};
