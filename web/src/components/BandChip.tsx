import { CircleCheck, CircleDashed, Eye, OctagonX } from "lucide-react";
import type { CSSProperties } from "react";
import { BAND_COLOR, BAND_LABEL, BAND_TEXT } from "../lib/bands";
import type { Band } from "../types";

export const BAND_ICON = {
  green: CircleCheck,
  amber: Eye,
  red: OctagonX,
} as const;

/** Colour + icon + word, so colour is never the only signal. */
export default function BandChip({
  band,
  size = "sm",
}: {
  band: Band | null;
  size?: "sm" | "xs";
}) {
  const pad =
    size === "xs" ? "px-1.5 py-px text-[11px]" : "px-2 py-0.5 text-xs";
  if (!band) {
    return (
      <span
        className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full font-medium text-muted ring-1 ring-inset ring-line-strong ${pad}`}
      >
        <CircleDashed size={12} aria-hidden="true" />
        Not scored
      </span>
    );
  }
  const Icon = BAND_ICON[band];
  const color = BAND_COLOR[band];
  const style = {
    color: BAND_TEXT[band],
    backgroundColor: `${color}14`,
    "--tw-ring-color": `${color}47`,
  } as CSSProperties;
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full font-semibold ring-1 ring-inset ${pad}`}
      style={style}
    >
      <Icon size={12} strokeWidth={2.4} aria-hidden="true" />
      {BAND_LABEL[band]}
    </span>
  );
}
