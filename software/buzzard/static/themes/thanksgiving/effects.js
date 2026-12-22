// Thanksgiving: what drifts over the TV, and the sounds (see /static/season.js).
import { sky, seasonSounds } from "/static/season.js";

export function start({ page, theme }) {
  if (page === "tv") sky(theme, ["fall", "fall"]);
}

// The winner's tune: "Simple Gifts" (Joseph Brackett, 1848).
export const sounds = seasonSounds({
  voice: "pluck", chord: "F4 A4 C5 F5", accent: "blocks", beat: 0.42,
  tune: "C5:0.5 C5:0.5 F5 F5:0.5 G5:0.5 A5:0.5 F5:0.5 A5:0.5 Bb5:0.5 C6 C6:0.5 Bb5:0.5 A5:2",
});
