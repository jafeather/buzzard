// Valentine's Day: what drifts over the TV, and the sounds (see /static/season.js).
import { sky, seasonSounds } from "/static/season.js";

export function start({ page, theme }) {
  if (page === "tv") sky(theme, ["rise", "fall"]);
}

// The winner's tune: "Ode to Joy" (Beethoven, 1824).
export const sounds = seasonSounds({
  voice: "pluck", chord: "C5 E5 G5 C6", accent: "heartbeat", beat: 0.24,
  tune: "E5 E5 F5 G5 G5 F5 E5 D5 C5 C5 D5 E5 E5:1.5 D5:0.5 D5:2",
});
