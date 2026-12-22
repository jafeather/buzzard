// Halloween: what drifts over the TV, and the sounds (see /static/season.js).
import { sky, seasonSounds } from "/static/season.js";

export function start({ page, theme }) {
  if (page === "tv") sky(theme, ["fly", "rise"]);
}

// The winner's tune: "In the Hall of the Mountain King" (Grieg, 1875).
export const sounds = seasonSounds({
  voice: "pluck", chord: "A4 C5 E5 A5", accent: "spooky", beat: 0.17,
  tune: "A4 B4 C5 D5 E5 C5 E5:2 D#5 B4 D#5:2 D5 Bb4 D5:2 A4 B4 C5 D5 E5 C5 E5 A5 G5 E5 C5 E5 G5:4",
});
