// Easter and spring: what drifts over the TV, and the sounds (see /static/season.js).
import { sky, seasonSounds } from "/static/season.js";

export function start({ page, theme }) {
  if (page === "tv") sky(theme, ["fall", "fly"]);
}

// The winner's tune: "Spring" from The Four Seasons (Vivaldi, 1725).
export const sounds = seasonSounds({
  voice: "flute", chord: "E5 G#5 B5 E6", accent: "blocks", beat: 0.25,
  tune: "E5 G#5 G#5 G#5 F#5:0.5 E5:0.5 B5:3 B5:0.5 A5:0.5 G#5 G#5 G#5 F#5:0.5 E5:0.5 B5:3",
});
