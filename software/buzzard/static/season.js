// What the seasonal themes share: their little pictures drifting over the TV, and a kit for their
// sounds. A theme's effects.js calls sky() from start(), and exports seasonSounds({...}).
// The Apple TV app has the same in BuzzardKit (SeasonSky.swift, SeasonSounds.swift).
import { tone, bell, PITCH, SOUNDS } from "/static/sounds.js";

// ---- pictures ----------------------------------------------------------------------------
// `moves`, one per picture in theme.bits: "fall" (and turn), "rise" (upright, swaying) or "fly"
// (across, bobbing). Lively on the title screen; during play only a few, small and faint, so the
// words stay easy to read. The Daily Double screen gets a burst of them. `fireworks`: colours for
// bursts near the top corners.
export function sky(theme, moves, { fireworks = null } = {}) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const c = document.createElement("canvas"), g = c.getContext("2d");
  c.id = "season-sky";
  document.body.appendChild(c);
  const pics = theme.bits.map((src) => Object.assign(new Image(), { src }));
  const TITLE = 16, PLAY = 7, R = Math.random;
  let W = 0, H = 0, S = 1, bits = [], burst = [], sparks = [], nextFire = 0, wasDD = false;
  const make = (i) => ({ pic: i % pics.length, x: R(), y: R(), size: 34 + R() * 26, v: 30 + R() * 35,
    turn: R() * 6.283, spin: (R() - 0.5) * 1.2, sway: R() * 6.283, dir: R() < 0.5 ? -1 : 1, a: 0.75 + R() * 0.25 });
  const reset = () => { W = c.width = innerWidth; H = c.height = innerHeight; S = H / 1080; };
  reset();
  addEventListener("resize", reset);
  bits = Array.from({ length: TITLE }, (_, i) => make(i));

  const draw = (pic, x, y, size, angle, alpha) => {
    if (!pic.complete || !pic.naturalWidth) return;
    g.globalAlpha = alpha;
    g.setTransform(Math.cos(angle), Math.sin(angle), -Math.sin(angle), Math.cos(angle), x, y);
    g.drawImage(pic, -size / 2, -size / 2, size, size);
  };
  // The title screen's two QR cards stay clear, so phones can scan them: 1 away from them, 0 over them.
  const clear = (x, y) => {
    const dx = Math.max(0, Math.min(x / W, 1 - x / W) - 0.43), dy = Math.max(0, 0.71 - y / H, y / H - 0.93);
    return Math.min(1, Math.hypot(dx, dy) / 0.05);
  };
  const fire = () => {
    const x = ((R() < 0.5 ? 0.04 : 0.76) + R() * 0.2) * W, y = (0.08 + R() * 0.25) * H;
    const color = fireworks[(R() * fireworks.length) | 0];
    for (let i = 0; i < 36; i++) {
      const a = (i / 36) * 6.283 + R() * 0.1, v = (120 + R() * 90) * S;
      sparks.push({ x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, life: 1, color });
    }
  };
  let last = performance.now();
  const step = (now) => {
    requestAnimationFrame(step);
    const dt = Math.min(0.1, (now - last) / 1000);
    if (dt < 1 / 31) return;                                   // ~30 fps is plenty, and light on the Pi
    last = now;
    const title = !!document.querySelector(".ov-screen.title:not(.leaving)");
    const dd = !!document.querySelector(".ov-screen:not(.leaving) .dd-title");
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, W, H);

    bits.forEach((b, i) => {
      const move = moves[b.pic], m = 40 * S;                   // m: how far off screen they turn round
      b.sway += dt * 1.1;
      let x, y, angle;
      if (move === "fly") {
        b.x += (b.dir * b.v * 1.6 * S * dt) / W;
        if (b.x < -0.04 || b.x > 1.04) { b.x = b.dir > 0 ? -0.04 : 1.04; b.y = R(); }
        x = b.x * W; y = b.y * H + Math.sin(b.sway * 2) * 22 * S; angle = Math.sin(b.sway * 2) * 0.18;
      } else {
        const up = move === "rise";
        b.y += ((up ? -1 : 1) * b.v * S * dt) / H;
        if (up ? b.y * H < -m : b.y * H > H + m) { b.y = up ? 1 + m / H : -m / H; b.x = R(); }
        b.turn += b.spin * dt;
        x = b.x * W + Math.sin(b.sway) * 18 * S; y = b.y * H; angle = up ? Math.sin(b.sway) * 0.14 : b.turn;
      }
      if (title) draw(pics[b.pic], x, y, b.size * S, angle, b.a * clear(x, y));
      else if (i < PLAY) draw(pics[b.pic], x, y, b.size * 0.65 * S, angle, b.a * 0.5);
    });

    if (dd && !wasDD) {
      burst = Array.from({ length: 28 }, (_, i) => {
        const a = (i / 28) * 6.283 + R() * 0.2, v = (380 + R() * 420) * S;
        return { pic: i % pics.length, x: W / 2, y: H * 0.42, vx: Math.cos(a) * v, vy: Math.sin(a) * v - 160 * S,
          size: (40 + R() * 30) * S, turn: R() * 6.283, spin: (R() - 0.5) * 5, life: 1 };
      });
    }
    wasDD = dd;
    burst = burst.filter((p) => (p.life -= dt / 2) > 0);
    for (const p of burst) {
      p.vx *= 1 - 0.9 * dt; p.vy = p.vy * (1 - 0.9 * dt) + 320 * S * dt;
      p.x += p.vx * dt; p.y += p.vy * dt; p.turn += p.spin * dt;
      draw(pics[p.pic], p.x, p.y, p.size, p.turn, Math.min(1, p.life * 2));
    }

    g.setTransform(1, 0, 0, 1, 0, 0);
    if (fireworks && now > nextFire) { fire(); nextFire = now + (title ? 900 + R() * 1200 : 7000 + R() * 6000); }
    sparks = sparks.filter((p) => (p.life -= dt * 0.8) > 0);
    for (const p of sparks) {
      p.x += p.vx * dt; p.y += p.vy * dt;
      p.vx *= 0.96; p.vy = p.vy * 0.96 + 60 * S * dt;
      g.globalAlpha = p.life; g.fillStyle = p.color;
      g.beginPath(); g.arc(p.x, p.y, 2.6 * S, 0, 6.283); g.fill();
    }
    g.globalAlpha = 1;
  };
  requestAnimationFrame(step);
}

// ---- sounds ------------------------------------------------------------------------------
// Instruments: (frequency, start, length, gain).
export const VOICES = {
  bell,
  pluck: (f, t, d, g) => { tone(f, t, d * 0.8, { type: "triangle", gain: g * 1.5 }); tone(f * 2, t, d * 0.35, { gain: g * 0.6 }); },
  mallet: (f, t, d, g) => { tone(f, t, d * 0.8, { gain: g * 2 }); tone(f * 4, t, 0.09, { gain: g * 0.7 }); },
  flute: (f, t, d, g) => { tone(f, t, d, { gain: g * 1.7 }); tone(f * 2, t, d * 0.9, { type: "triangle", gain: g * 0.25 }); },
  brass: (f, t, d, g) => { tone(f, t, d, { type: "sawtooth", gain: g * 0.6 }); tone(f, t, d, { type: "triangle", gain: g }); },
  toy: (f, t, d, g) => { tone(f, t, d * 0.6, { type: "triangle", gain: g * 1.4 }); tone(f * 3, t, 0.12, { gain: g * 0.8 }); tone(f * 6.3, t, 0.05, { gain: g * 0.4 }); },
};
// A little something under the big moments.
export const ACCENTS = {
  heartbeat: (t) => [0, 0.22, 0.9, 1.12].forEach((at, i) => tone(i % 2 ? 58 : 72, t + at, 0.18, { gain: i % 2 ? 0.3 : 0.4, slideTo: 42 })),
  drum: (t) => [0, 0.18, 0.36, 0.45, 0.54].forEach((at) => tone(170, t + at, 0.12, { type: "triangle", gain: 0.25, slideTo: 90 })),
  roll: (t) => { for (let i = 0; i < 16; i++) tone(i % 2 ? 210 : 190, t + i * 0.045, 0.06, { type: "square", gain: 0.02 + i * 0.003 }); },
  spooky: (t) => { tone(440, t, 0.7, { gain: 0.12, slideTo: 740 }); tone(740, t + 0.65, 0.8, { gain: 0.12, slideTo: 392 }); },
  blocks: (t) => [0, 0.12, 0.24, 0.42].forEach((at, i) => tone(i % 2 ? 900 : 1200, t + at, 0.06, { type: "triangle", gain: 0.22 })),
  shimmer: (t) => [2093, 2637, 3136, 2637, 3520, 4186].forEach((f, i) => tone(f, t + i * 0.07, 0.35, { gain: 0.05 })),
};
const SEMITONE = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
// "C4", "Eb5", "F#4" to hertz.
export const hz = (n) => 440 * 2 ** ((SEMITONE[n[0]] + (n[1] === "#" ? 1 : n[1] === "b" ? -1 : 0) + 12 * (+n.at(-1) + 1) - 69) / 12);

// voice: an instrument. chord: four notes, low to high. accent: under the start, the Daily Double
// and the end. tune: the winner's melody as "note:beats note:beats…" (one beat when left out), beat
// seconds each. Every tune is in the public domain.
export function seasonSounds({ voice, chord, accent, tune, beat }) {
  const v = VOICES[voice], a = ACCENTS[accent], c = chord.split(" ").map(hz);
  const up = (t, gap, len, gain) => c.forEach((f, i) => v(f, t + i * gap, len, gain));
  return {
    start: () => { a(0); up(0.3, 0.13, 0.8, 0.11); },
    open: () => v(c[3], 0, 0.4, 0.1),
    joined: (p) => { const f = PITCH[p] || 784; v(f, 0, 0.25, 0.11); v(f * 1.5, 0.11, 0.4, 0.11); },
    buzz: (p) => { SOUNDS.buzz(p); v((PITCH[p] || 784) * 2, 0.05, 0.4, 0.05); },
    correct: () => { up(0, 0.08, 0.5, 0.12); v(c[3] * 1.5, 0.34, 0.7, 0.1); },
    daily_double: () => { a(0); tone(300, 0.5, 0.6, { type: "triangle", gain: 0.1, slideTo: 1200 }); up(1.1, 0.08, 0.9, 0.12); },
    final: () => c.slice(0, 3).forEach((f, i) => v(f, i * 0.4, 0.9, 0.14)),
    done: () => {
      let t = 0;
      for (const n of tune.split(" ")) {
        const [name, beats = 1] = n.split(":");
        v(hz(name), t, Math.max(0.3, beats * beat * 1.15), 0.13);
        t += beats * beat;
      }
      a(t); up(t, 0.05, 1.4, 0.11);
    },
  };
}
