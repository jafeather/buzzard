// New Year's theme effects: falling confetti and fireworks on the TV, party-horn sounds.
// Loaded by shared.js applyTheme(): start({page}) runs once; `sounds` replaces the matching
// sound effects in /static/sounds.js.
import { tone, bell, PITCH, SOUNDS } from "/static/sounds.js";

const COLORS = ["#ffd35a", "#fff6e0", "#3fc9b4", "#ff6f91", "#bfa2ff", "#ffb13b"];

export function start({ page }) {
  if (page !== "tv") return;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  sky();
}

// One canvas for both, at ~30 fps, so it stays light on the Pi 4. Confetti falls all the time
// (sparse); fireworks burst near the top corners, often on the title screen and now and then
// during play, away from the board's middle.
function sky() {
  const c = document.createElement("canvas");
  c.id = "ny-sky";
  document.body.appendChild(c);
  const g = c.getContext("2d");
  let W = 0, H = 0, S = 1, bits = [], sparks = [], nextBurst = 0;
  const reset = () => {
    W = c.width = innerWidth; H = c.height = innerHeight; S = H / 1080;
    const n = Math.round(Math.min(70, (W * H) / 32000));
    bits = Array.from({ length: n }, () => newBit(true));
  };
  const newBit = (anywhere) => ({
    x: Math.random() * W, y: anywhere ? Math.random() * H : -12,
    w: 6 + Math.random() * 6, h: 3 + Math.random() * 3, v: 40 + Math.random() * 50,
    spin: Math.random() * 6.283, vs: 2 + Math.random() * 4, sway: Math.random() * 6.283,
    color: COLORS[(Math.random() * COLORS.length) | 0], a: 0.55 + Math.random() * 0.4,
  });
  const onTitle = () => !!document.querySelector(".ov-screen.title:not(.leaving)");
  const burst = () => {
    const left = Math.random() < 0.5;
    const x = (left ? 0.04 + Math.random() * 0.2 : 0.76 + Math.random() * 0.2) * W;
    const y = (0.08 + Math.random() * 0.25) * H;
    const color = COLORS[(Math.random() * COLORS.length) | 0];
    const n = 36;
    for (let i = 0; i < n; i++) {
      const a = (i / n) * 6.283 + Math.random() * 0.1, sp = (120 + Math.random() * 90) * S;
      sparks.push({ x, y, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp, life: 1, color });
    }
  };
  reset();
  addEventListener("resize", reset);
  let last = performance.now();
  const step = (now) => {
    const dt = Math.min(0.1, (now - last) / 1000);
    if (dt >= 1 / 30) {
      last = now;
      if (now > nextBurst) {
        burst();
        nextBurst = now + (onTitle() ? 900 + Math.random() * 1200 : 7000 + Math.random() * 6000);
      }
      g.clearRect(0, 0, W, H);
      for (const b of bits) {
        b.y += b.v * dt * S;
        b.sway += dt * 1.2; b.x += Math.sin(b.sway) * 18 * dt;
        b.spin += b.vs * dt;
        if (b.y > H + 12) Object.assign(b, newBit(false));
        g.globalAlpha = b.a;
        g.fillStyle = b.color;
        g.save(); g.translate(b.x, b.y); g.rotate(b.spin);
        g.fillRect(-b.w * S, -b.h * S * Math.abs(Math.cos(b.spin * 1.7)), b.w * 2 * S, b.h * 2 * S * Math.abs(Math.cos(b.spin * 1.7)) + 1);
        g.restore();
      }
      sparks = sparks.filter((p) => p.life > 0);
      for (const p of sparks) {
        p.x += p.vx * dt; p.y += p.vy * dt;
        p.vx *= 0.96; p.vy = p.vy * 0.96 + 60 * S * dt;    // drag and a little gravity
        p.life -= dt * 0.8;
        g.globalAlpha = Math.max(0, p.life);
        g.fillStyle = p.color;
        g.beginPath(); g.arc(p.x, p.y, 2.6 * S, 0, 6.283); g.fill();
      }
      g.globalAlpha = 1;
    }
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// ---- sounds: party horns and fireworks ---------------------------------------------------
// A party horn: a buzzy reed that blows up to its note and wobbles a little.
function horn(freq, start = 0, dur = 0.5, gain = 0.07) {
  tone(freq * 0.7, start, 0.08, { type: "sawtooth", gain, slideTo: freq });
  tone(freq, start + 0.07, dur, { type: "sawtooth", gain });
  tone(freq * 1.01, start + 0.07, dur, { type: "square", gain: gain * 0.4 });
}
// A firework: a whistle going up, then a pop and crackle.
function firework(start = 0) {
  tone(700, start, 0.45, { type: "sine", gain: 0.05, slideTo: 2200 });
  tone(90, start + 0.45, 0.35, { type: "triangle", gain: 0.2, slideTo: 40 });
  for (let i = 0; i < 10; i++) bell(2200 + Math.random() * 2400, start + 0.5 + Math.random() * 0.6, 0.12, 0.04);
}
const NOTE = { F4: 349, G4: 392, A4: 440, Bb4: 466, C5: 523, D5: 587, F5: 698 };

export const sounds = {
  start: () => { horn(NOTE.C5, 0, 0.35); horn(NOTE.F5, 0.35, 0.6); firework(0.6); },
  open: () => bell(1760, 0, 0.5, 0.1),
  joined: (p) => horn(PITCH[p] || 784, 0, 0.25, 0.06),
  buzz: (p) => { SOUNDS.buzz(p); bell((PITCH[p] || 784) * 2, 0.05, 0.5, 0.05); },
  correct: () => { [NOTE.C5, NOTE.F5, NOTE.A4 * 2, NOTE.C5 * 2].forEach((f, i) => bell(f, i * 0.07, 0.8, 0.1)); horn(NOTE.F5, 0.3, 0.3, 0.05); },
  daily_double: () => { firework(0); firework(0.35); [1568, 2093, 2637].forEach((f, i) => bell(f, 0.9 + i * 0.08, 1, 0.1)); },
  final: () => [NOTE.C5, NOTE.F5, NOTE.A4 * 2].forEach((f, i) => horn(f, i * 0.4, 0.6, 0.06)),
  // The opening of "Auld Lang Syne" (traditional Scottish air: public domain), on bells,
  // then fireworks.
  done: () => {
    const q = 0.3, tune = [["C5", 1], ["F5", 1.5], ["F5", 0.5], ["F5", 1], ["A4", 1], ["G4", 1.5],
                           ["F4", 0.5], ["G4", 1], ["A4", 1], ["F4", 1.5], ["F4", 0.5], ["A4", 1], ["C5", 1], ["D5", 3]];
    let t = 0;
    for (const [n, len] of tune) { bell(NOTE[n] * 2, t, Math.max(0.5, len * q * 2), 0.13); t += len * q; }
    firework(t); firework(t + 0.4); firework(t + 0.9);
  },
};
