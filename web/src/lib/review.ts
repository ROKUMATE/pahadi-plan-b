import type { ParsedDay } from "../types";
import { placeRank } from "./coverage";
import { SEGMENTS, type Segment } from "./corridor";
import { fmtDay } from "./format";

/** Which road chips the review step shows for a day.
 *  - Not monitored (no roads): none, until the user asks to add roads by hand.
 *  - Monitored: only the selected roads, until the user opens "Edit roads".
 *  - Opened: every corridor segment. */
export function visibleSegments(
  day: Pick<ParsedDay, "segment_ids">,
  opened: boolean,
): Segment[] {
  if (opened) return SEGMENTS;
  return day.segment_ids
    .map((id) => SEGMENTS.find((s) => s.id === id))
    .filter((s): s is Segment => !!s);
}

export const LABEL_MAX_PLAIN = 40;

const range = (days: Pick<ParsedDay, "date">[]) => {
  const dates = days
    .map((d) => d.date)
    .filter(Boolean)
    .sort();
  if (dates.length === 0) return "";
  const short = (d: string) => fmtDay(d).replace(/^\w+ /, "");
  return dates.length === 1 || dates[0] === dates[dates.length - 1]
    ? short(dates[0])
    : `${short(dates[0])} – ${short(dates[dates.length - 1])}`;
};

/** A trip name that reads well and fits. A short parsed label is kept. A long one becomes
 *  "<first place> → <furthest corridor place>, <date range>" (from the days' places), or, with
 *  no places to go on, is cut at a word boundary. */
export function shortenLabel(
  label: string,
  days: Pick<ParsedDay, "date" | "places">[],
): string {
  const text = label.trim();
  if (text.length > 0 && text.length <= LABEL_MAX_PLAIN) return text;
  const ordered = [...days].sort((a, b) => a.date.localeCompare(b.date));
  const first = ordered.flatMap((d) => d.places ?? [])[0];
  const furthest = ordered
    .flatMap((d) => d.places ?? [])
    .filter((p) => placeRank(p) >= 0)
    .sort((a, b) => placeRank(b) - placeRank(a))[0];
  if (first && furthest) {
    const route =
      first.toLowerCase() === furthest.toLowerCase()
        ? first
        : `${first} → ${furthest}`;
    const dates = range(ordered);
    return dates ? `${route}, ${dates}` : route;
  }
  if (text.length <= LABEL_MAX_PLAIN) return text || "My winter trip";
  const cut = text.slice(0, LABEL_MAX_PLAIN + 1);
  return `${cut.slice(0, Math.max(cut.lastIndexOf(" "), 20)).trimEnd()}…`;
}
