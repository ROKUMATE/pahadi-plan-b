import coverageJson from "../data/coverage.json";

export interface Stretch {
  id: string;
  name: string;
  places: string[];
}

export interface CorridorCoverage {
  id: string;
  name: string;
  stretches: Stretch[];
  places: string[];
}

/** The corridors we watch and the places recognised on each (scripts/export_web_data.py). */
export const COVERAGE = coverageJson as CorridorCoverage[];

/** Position of a place along the first corridor that knows it (Delhi = 0), or -1. */
export function placeRank(place: string): number {
  const low = place.trim().toLowerCase();
  let offset = 0;
  for (const c of COVERAGE) {
    const i = c.places.findIndex((p) => p.toLowerCase() === low);
    if (i >= 0) return offset + i;
    offset += c.places.length;
  }
  return -1;
}
