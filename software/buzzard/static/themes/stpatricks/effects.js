// St. Patrick's Day: what drifts over the TV, and the sounds (see /static/season.js).
import { sky, seasonSounds } from "/static/season.js";

export function start({ page, theme }) {
  if (page === "tv") sky(theme, ["fall", "fall"]);
}

// The winner's tune: "The Irish Washerwoman" (traditional jig).
export const sounds = seasonSounds({
  voice: "flute", chord: "G5 B5 D6 G6", accent: "drum", beat: 0.13,
  tune: "D6 C6 B5 G5 G5 D5 G5 G5 B5 G5 B5 D6 C6 B5 C6 B5 C6 A5 D6 C6 B5 G5 G5 G5:3",
});
