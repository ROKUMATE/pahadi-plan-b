import { EyeOff } from "lucide-react";
import { BAND_COLOR, dayBand } from "../lib/bands";
import { fmtDay } from "../lib/format";
import type { Decision, TripDay } from "../types";
import BandChip from "./BandChip";

/** One compact tile per trip day, coloured by the worst band on that day's roads. */
export default function DayStrip({
  days,
  decision,
}: {
  days: TripDay[];
  decision: Decision | null;
}) {
  return (
    <ol
      aria-label="Trip days"
      className="grid auto-cols-fr gap-2 sm:grid-flow-col"
    >
      {days.map((day) => {
        const band = dayBand(day, decision);
        const off = day.segment_ids.length === 0;
        return (
          <li
            key={day.date}
            className={`relative min-w-0 overflow-hidden rounded-control border border-line bg-surface px-3 py-2 shadow-card ${
              off ? "opacity-60" : ""
            }`}
          >
            <span
              className="absolute inset-x-0 top-0 h-0.5"
              style={{
                background: band ? BAND_COLOR[band] : "rgb(148 163 184 / 0.25)",
              }}
              aria-hidden="true"
            />
            <div className="flex items-center justify-between gap-2">
              <span className="whitespace-nowrap font-mono text-[12px] text-snow tabular">
                {fmtDay(day.date)}
              </span>
              {off ? (
                <span
                  className="inline-flex items-center text-muted"
                  title="Not on a monitored route"
                  role="img"
                  aria-label="Not monitored"
                >
                  <EyeOff size={14} aria-hidden="true" />
                </span>
              ) : (
                <BandChip band={band} size="xs" />
              )}
            </div>
            <p
              className="mt-1 truncate text-[12px] text-muted"
              title={day.activity}
            >
              {day.activity}
            </p>
          </li>
        );
      })}
    </ol>
  );
}
