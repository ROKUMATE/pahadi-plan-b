const IST = "Asia/Kolkata";

/** "Sat 19 Dec" for a YYYY-MM-DD date (no time zone shifts). */
export function fmtDay(date: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  }).format(new Date(`${date}T00:00:00Z`));
}

/** "Sat 19 Dec, 22:17 IST" for an ISO timestamp. */
export function fmtTime(iso: string): string {
  const text = new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: IST,
  }).format(new Date(iso));
  return `${text} IST`;
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}
