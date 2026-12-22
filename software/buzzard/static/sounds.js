// Original sound effects, synthesized with the Web Audio API (no audio files, no licensing).
let ctx = null, master = null, level = 0.8, muted = false;
export function enableSound() {
  if (!ctx) {
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    master = ctx.createGain();
    master.connect(ctx.destination);
    applyLevel();
  }
  if (ctx.state === "suspended") ctx.resume();
  return ctx.state === "running";
}
// Host-page settings: on/off and volume (0-100). Volume is perceptual (squared).
export function setSound(on, volume) {
  muted = !on;
  level = Math.max(0, Math.min(100, volume ?? 80)) / 100;
  applyLevel();
}
function applyLevel() { if (master) master.gain.setTargetAtTime(muted ? 0 : level * level, ctx.currentTime, 0.02); }
export const soundReady = () => !!ctx && ctx.state === "running";

export function tone(freq, start, dur, { type = "sine", gain = 0.25, slideTo = null } = {}) {
  if (!ctx) return;
  const t = ctx.currentTime + start;
  const o = ctx.createOscillator(), g = ctx.createGain();
  o.type = type;
  o.frequency.setValueAtTime(freq, t);
  if (slideTo) o.frequency.exponentialRampToValueAtTime(slideTo, t + dur);
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(gain, t + 0.01);
  g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  o.connect(g).connect(master);
  o.start(t);
  o.stop(t + dur + 0.05);
}

const PITCH = { R: 659, G: 784, B: 880, Y: 988 };

export const SOUNDS = {
  open: () => tone(1320, 0, 0.08, { type: "triangle", gain: 0.12 }),
  left: (p) => { const f = PITCH[p] || 784; tone(f * 2, 0, 0.1, { type: "triangle", gain: 0.14 }); tone(f, 0.09, 0.2, { type: "triangle", gain: 0.14 }); },
  joined: (p) => { const f = PITCH[p] || 784; tone(f, 0, 0.1, { type: "triangle", gain: 0.18 }); tone(f * 2, 0.09, 0.22, { type: "triangle", gain: 0.18 }); },
  buzz: (p) => { const f = PITCH[p] || 784; tone(f, 0, 0.12, { type: "square", gain: 0.12 }); tone(f * 1.5, 0.1, 0.25, { type: "triangle", gain: 0.2 }); },
  correct: () => [523, 659, 784, 1047].forEach((f, i) => tone(f, i * 0.08, 0.3, { type: "triangle" })),
  wrong: () => { tone(220, 0, 0.25, { type: "sawtooth", gain: 0.12 }); tone(165, 0.22, 0.45, { type: "sawtooth", gain: 0.12 }); },
  timeout: () => [880, 740, 587].forEach((f, i) => tone(f, i * 0.18, 0.14, { type: "square", gain: 0.1 })),
  early: () => tone(180, 0, 0.12, { type: "square", gain: 0.1 }),
  daily_double: () => { tone(300, 0, 0.6, { type: "sawtooth", gain: 0.08, slideTo: 1200 }); [1568, 2093, 2637].forEach((f, i) => tone(f, 0.55 + i * 0.07, 0.25)); },
  final: () => [392, 523, 659].forEach((f, i) => tone(f, i * 0.35, 0.6, { type: "triangle", gain: 0.2 })),
  done: () => [523, 659, 784, 659, 784, 1047].forEach((f, i) => tone(f, i * 0.12, i === 5 ? 0.8 : 0.2, { type: "triangle" })),
  // Quiz ladder
  question: () => { tone(330, 0, 0.18, { type: "triangle", gain: 0.12 }); tone(494, 0.14, 0.3, { type: "triangle", gain: 0.12 }); },
  select: (p) => tone(PITCH[p] || 784, 0, 0.14, { type: "triangle", gain: 0.2 }),
  lock: () => { tone(196, 0, 0.5, { type: "sawtooth", gain: 0.08, slideTo: 98 }); [0.5, 1, 1.5].forEach((t) => { tone(82, t, 0.16, { gain: 0.35 }); tone(73, t + 0.18, 0.16, { gain: 0.25 }); }); },
  safe: () => { SOUNDS.correct(); [1319, 1568, 2093].forEach((f, i) => tone(f, 0.4 + i * 0.09, 0.4, { type: "triangle", gain: 0.18 })); },
  top: () => { [523, 523, 659, 784, 659, 784, 1047, 1319, 1568].forEach((f, i) => tone(f, i * 0.14, i === 8 ? 1.4 : 0.25, { type: "triangle" }));
    [262, 330, 392, 523].forEach((f) => tone(f, 1.15, 1.5, { type: "triangle", gain: 0.12 })); },
  lifeline: () => [784, 988, 1175].forEach((f, i) => tone(f, i * 0.07, 0.25, { type: "sine", gain: 0.2 })),
  family_over: () => { tone(988, 0, 0.12, { type: "square", gain: 0.08 }); tone(988, 0.2, 0.25, { type: "square", gain: 0.08 }); },
  walked: () => [784, 659, 784, 1047].forEach((f, i) => tone(f, i * 0.14, 0.3, { type: "triangle", gain: 0.2 })),
  over: () => [392, 330, 262].forEach((f, i) => tone(f, i * 0.2, 0.4, { type: "triangle", gain: 0.18 })),
};

// A bell: a few inharmonic partials with a long ring (for themes, e.g. sleigh bells).
export function bell(freq, start = 0, dur = 0.9, gain = 0.12) {
  [[1, 1], [2.76, 0.5], [5.4, 0.25], [8.9, 0.12]].forEach(([m, g]) => {
    if (freq * m < 16000) tone(freq * m, start, dur / (1 + m * 0.25), { type: "sine", gain: gain * g });
  });
}

// A theme can replace any of the sounds above (its effects module exports `sounds`).
let themeSounds = {};
export function setThemeSounds(s) { themeSounds = s || {}; }

export function play(event) {
  if (muted || !soundReady() || !event) return;
  const f = themeSounds[event.type] || SOUNDS[event.type];
  if (f) f(event.player);
}
export { PITCH };

// Clue readings (docs/read-aloud.md): audio the hub made ahead of time, played through the same
// volume and on/off as the sound effects. One at a time; a new one or stopClip() cuts it off.
let clipSrc = null, clipToken = 0;
export function stopClip() {
  clipToken++;
  if (clipSrc) { try { clipSrc.stop(); } catch { /* already ended */ } clipSrc = null; }
}
export async function playClip(bytes) {
  stopClip();
  const my = clipToken;
  if (muted || !soundReady()) return;
  const buf = await ctx.decodeAudioData(bytes.slice(0));   // decoding detaches the buffer: keep the cached copy
  if (my !== clipToken) return;                             // stopped (or replaced) while decoding
  const src = ctx.createBufferSource();
  src.buffer = buf;
  src.connect(master);
  clipSrc = src;
  await new Promise((done) => { src.onended = done; src.start(); });
  if (clipSrc === src) clipSrc = null;
}
