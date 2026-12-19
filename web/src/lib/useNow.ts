import { useEffect, useState } from "react";

/** The current time, refreshed every ``intervalMs``. Keep it in small leaf components so the
 * tick does not re-render the map. */
export function useNow(intervalMs: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}
