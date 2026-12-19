const PERIOD_MS = 30 * 60_000;

/** When the collector's 30-minute schedule fires next. ``anchor`` is a time it is known to fire
 * (the schedule's creation time, baked in at deploy); without one, the next :00 or :30. */
export function nextTick(
  now: number,
  anchor: number | null,
  periodMs = PERIOD_MS,
): number {
  const base = anchor ?? 0;
  const passed = Math.floor((now - base) / periodMs) + 1;
  return base + passed * periodMs;
}

/** "12:41" (mm:ss) until ``target``, never negative. */
export function countdown(now: number, target: number): string {
  const secs = Math.max(0, Math.ceil((target - now) / 1000));
  const m = Math.floor(secs / 60);
  const s = secs % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

/** "just now", "4 min ago", "2 h ago". */
export function since(now: number, at: number): string {
  const min = Math.floor((now - at) / 60_000);
  if (min < 1) return "just now";
  if (min < 60) return `${min} min ago`;
  const h = Math.floor(min / 60);
  if (h < 48) return `${h} h ago`;
  return `${Math.floor(h / 24)} days ago`;
}

const rawAnchor = import.meta.env.VITE_TICK_ANCHOR;
const parsed = rawAnchor ? Date.parse(rawAnchor) : NaN;

export const TICK_ANCHOR: number | null = Number.isNaN(parsed) ? null : parsed;
export const TICK_ENABLED: boolean =
  import.meta.env.VITE_TICK_ENABLED !== "false";
