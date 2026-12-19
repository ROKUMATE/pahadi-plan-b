import type { Band, Decision } from "../types";

const STATUS: Record<string, string> = {
  closed: "Closed",
  restricted_4x4: "4x4 only",
  one_way: "One-way traffic",
  open: "Reported open",
  unknown: "Unclear status",
};

const SOURCE: Record<string, string> = {
  police: "police",
  sachet: "NDMA alert",
  imd: "IMD",
  news: "news",
};

function ago(hours: number): string {
  const minutes = Math.round(hours * 60);
  if (minutes < 1) return "just now";
  if (minutes < 90) return `${minutes} min ago`;
  return `${Math.round(hours)} h ago`;
}

/** Turn one scorer line ("ATN-SIS: restricted_4x4 (news, 0.5h old, conf 0.8) + 18cm snow next
 * 12h, min -8°C, vis 150m") into plain words: "4x4 only · news, 30 min ago · 18 cm snow
 * forecast". Unknown bits are dropped rather than shown raw. */
export function readableWhy(reason: string): string {
  const parts: string[] = [];
  for (const chunk of reason.split(" + ")) {
    const signal = chunk.match(/^(\w+) \((\w+), ([\d.]+)h old/);
    if (signal) {
      const [, status, source, hours] = signal;
      if (STATUS[status]) parts.push(STATUS[status]);
      parts.push(`${SOURCE[source] ?? source}, ${ago(Number(hours))}`);
      continue;
    }
    for (const bit of chunk.split(", ")) {
      const snow = bit.match(/^([\d.]+)cm snow/);
      const cold = bit.match(/^min (-?[\d.]+)°C/);
      const vis = bit.match(/^vis ([\d.]+)m/);
      if (snow) parts.push(`${snow[1]} cm snow forecast`);
      else if (cold) parts.push(`down to ${cold[1].replace("-", "−")}°C`);
      else if (vis) parts.push(`visibility ${vis[1]} m`);
    }
  }
  return parts.slice(0, 3).join(" · ");
}

/** The one-line reason for a segment's band, for the map tooltip and the timeline. */
export function whyLine(segId: string, decision: Decision | null): string {
  const band: Band | undefined = decision?.bands[segId];
  if (!decision || !band) return "Not checked yet";
  const line = decision.why.find((w) => w.startsWith(`${segId}: `));
  const text = line ? readableWhy(line.slice(segId.length + 2)) : "";
  if (text) return text;
  return band === "green"
    ? "No reports of trouble"
    : "Risk raised by recent reports";
}
