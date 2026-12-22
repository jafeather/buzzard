// Fourth of July: what drifts over the TV, and the sounds (see /static/season.js).
import { sky, seasonSounds } from "/static/season.js";

export function start({ page, theme }) {
  if (page === "tv") sky(theme, ["fall", "fall"], { fireworks: ["#ff4d5e", "#ffffff", "#5aa2ff", "#ffe07a"] });
}

// The winner's tune: "Yankee Doodle" (traditional).
export const sounds = seasonSounds({
  voice: "brass", chord: "C5 E5 G5 C6", accent: "roll", beat: 0.16,
  tune: "C5 C5 D5 E5 C5 E5 D5:2 C5 C5 D5 E5 C5:2 B4:2 C5 C5 D5 E5 F5 E5 D5 C5 B4 G4 A4 B4 C5:2 C5:2",
});
