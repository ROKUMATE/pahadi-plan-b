import type { Band, Decision, TripDay } from "../types";

export const BAND_COLOR: Record<Band, string> = {
  green: "#2e7d32",
  amber: "#f9a825",
  red: "#c62828",
};

/** Text is always shown with the colour. */
export const BAND_LABEL: Record<Band, string> = {
  green: "Clear",
  amber: "Caution",
  red: "Avoid",
};

const RANK: Record<Band, number> = { green: 0, amber: 1, red: 2 };

export function worse(a: Band, b: Band): Band {
  return RANK[b] > RANK[a] ? b : a;
}

/** Worst band over a day's segments, or null when the agent has not scored any of them. */
export function dayBand(day: TripDay, decision: Decision | null): Band | null {
  if (!decision) return null;
  let worst: Band | null = null;
  for (const id of day.segment_ids) {
    const band = decision.bands[id];
    if (band) worst = worst ? worse(worst, band) : band;
  }
  return worst;
}
