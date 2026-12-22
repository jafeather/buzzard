// Summer: what drifts over the TV, and the sounds (see /static/season.js).
import { sky, seasonSounds } from "/static/season.js";

export function start({ page, theme }) {
  if (page === "tv") sky(theme, ["fall", "rise"]);
}

// The winner's tune: "Take Me Out to the Ball Game" (Von Tilzer, 1908).
export const sounds = seasonSounds({
  voice: "mallet", chord: "C5 E5 G5 C6", accent: "blocks", beat: 0.24,
  tune: "C5:2 C6 A5 G5 E5 G5:3 D5:3 C5:2 C6 A5 G5 E5 G5:4",
});
