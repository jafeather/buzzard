// Winter: what drifts over the TV, and the sounds (see /static/season.js).
import { sky, seasonSounds } from "/static/season.js";

export function start({ page, theme }) {
  if (page === "tv") sky(theme, ["fall", "fall"]);
}

// The winner's tune: "Twinkle, Twinkle, Little Star" (traditional).
export const sounds = seasonSounds({
  voice: "bell", chord: "C5 E5 G5 C6", accent: "shimmer", beat: 0.26,
  tune: "C5 C5 G5 G5 A5 A5 G5:2 F5 F5 E5 E5 D5 D5 C5:2",
});
