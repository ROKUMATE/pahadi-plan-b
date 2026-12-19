import { useEffect, useRef } from "react";

/** Call ``tick`` now and then every ``intervalMs`` (null pauses it). The next call waits for the
 * previous one, so slow responses never pile up. */
export function usePolling(
  tick: () => Promise<void>,
  intervalMs: number | null,
): void {
  const latest = useRef(tick);
  useEffect(() => {
    latest.current = tick;
  });
  useEffect(() => {
    if (intervalMs === null) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const loop = async () => {
      await latest.current().catch(() => undefined);
      if (!stopped) timer = setTimeout(loop, intervalMs);
    };
    timer = setTimeout(loop, intervalMs);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [intervalMs]);
}
