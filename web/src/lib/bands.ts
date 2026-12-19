import type { Band, Decision, TripDay } from "../types";

export const BAND_COLOR: Record<Band, string> = {
  green: "#34d399",
  amber: "#fbbf24",
  red: "#f43f5e",
};

/** Band colour for text (chips, numbers): blocked rose is lightened to keep ≥ 4.5:1 on tinted
 * dark surfaces. Lines and swatches use BAND_COLOR. */
export const BAND_TEXT: Record<Band, string> = {
  green: "#34d399",
  amber: "#fbbf24",
  red: "#fb7185",
};

/** Always shown with the colour (and an icon): colour is never the only signal. */
export const BAND_LABEL: Record<Band, string> = {
  green: "Clear",
  amber: "Watch",
  red: "Blocked",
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

export function bandCounts(bands: Record<string, Band>): Record<Band, number> {
  const counts: Record<Band, number> = { green: 0, amber: 0, red: 0 };
  for (const band of Object.values(bands)) counts[band] += 1;
  return counts;
}
