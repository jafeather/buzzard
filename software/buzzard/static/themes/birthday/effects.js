// Birthday: what drifts over the TV, and the sounds (see /static/season.js).
import { sky, seasonSounds } from "/static/season.js";

export function start({ page, theme }) {
  if (page === "tv") sky(theme, ["rise", "fall"]);
}

// The winner's tune: "Happy Birthday to You" (Hill, 1893).
export const sounds = seasonSounds({
  voice: "toy", chord: "C5 E5 G5 C6", accent: "shimmer", beat: 0.36,
  tune: "G4:0.75 G4:0.25 A4 G4 C5 B4:2 G4:0.75 G4:0.25 A4 G4 D5 C5:2 F5:0.75 F5:0.25 E5 C5 D5 C5:2",
});
