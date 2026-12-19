import { countdown, nextTick, TICK_ANCHOR, TICK_ENABLED } from "../lib/tick";
import { useNow } from "../lib/useNow";

export function NextCheck() {
  const now = useNow(1000);
  return (
    <span className="font-mono tabular">
      {countdown(now, nextTick(now, TICK_ANCHOR))}
    </span>
  );
}

/** "● Agent live · next check in 12:41" (cyan pulse), or "Agent paused" when the schedule is off. */
export default function LiveIndicator() {
  if (!TICK_ENABLED) {
    return (
      <span className="inline-flex items-center gap-2 text-[13px] text-muted">
        <span className="size-2 rounded-full bg-faint" aria-hidden="true" />
        Agent paused
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap text-[13px] text-snow/90">
      <span
        className="live-dot relative size-2 rounded-full bg-glacier shadow-[0_0_10px_#7dd3fc]"
        aria-hidden="true"
      />
      <span>
        Agent live <span className="text-muted">·</span> next check in{" "}
        <NextCheck />
      </span>
    </span>
  );
}
