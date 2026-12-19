import { BAND_COLOR, dayBand } from "../lib/bands";
import { fmtDay } from "../lib/format";
import type { Decision, TripDay } from "../types";
import BandBadge from "./BandBadge";
import styles from "./DayStrip.module.css";

export default function DayStrip({
  days,
  decision,
}: {
  days: TripDay[];
  decision: Decision | null;
}) {
  return (
    <ol className={styles.list} aria-label="Trip days">
      {days.map((day) => {
        const band = dayBand(day, decision);
        return (
          <li
            key={day.date}
            className={styles.day}
            style={{ borderLeftColor: band ? BAND_COLOR[band] : "#b7c4d2" }}
          >
            <span className={styles.date}>{fmtDay(day.date)}</span>
            <span className={styles.activity}>{day.activity}</span>
            <BandBadge band={band} />
          </li>
        );
      })}
    </ol>
  );
}
