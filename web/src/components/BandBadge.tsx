import { BAND_COLOR, BAND_LABEL } from "../lib/bands";
import type { Band } from "../types";
import ui from "../ui.module.css";

/** Colour plus the word, so colour is never the only signal. */
export default function BandBadge({ band }: { band: Band | null }) {
  if (!band)
    return <span className={`${ui.badge} ${ui.muted}`}>Not scored yet</span>;
  const text = band === "amber" ? "#6b4a00" : BAND_COLOR[band];
  return (
    <span className={ui.badge} style={{ color: text }}>
      <span
        className={ui.dot}
        style={{ background: BAND_COLOR[band] }}
        aria-hidden="true"
      />
      {BAND_LABEL[band]}
    </span>
  );
}
