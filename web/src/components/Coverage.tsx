import { ChevronDown, MapPinned, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { COVERAGE } from "../lib/coverage";
import type { CorridorCoverage } from "../lib/coverage";
import { SEGMENTS, places } from "../lib/corridor";
import { Card } from "./ui";

const W = 150;
const H = 270;
const PAD = 14;

/** A small static map of a corridor's segments, drawn from the exported points (no tiles). */
export function RouteMiniMap({ corridor }: { corridor: CorridorCoverage }) {
  const ids = new Set(corridor.stretches.map((s) => s.id));
  const segs = SEGMENTS.filter((s) => ids.has(s.id));
  const pts = segs.flatMap((s) => s.points);
  const lat = pts.map((p) => p[0]);
  const lon = pts.map((p) => p[1]);
  const [minLat, maxLat] = [Math.min(...lat), Math.max(...lat)];
  const [minLon, maxLon] = [Math.min(...lon), Math.max(...lon)];
  // One scale for both axes, with longitude shortened by cos(latitude).
  const kx = Math.cos((((minLat + maxLat) / 2) * Math.PI) / 180);
  const scale = Math.min(
    (W - PAD * 2 - 60) / Math.max((maxLon - minLon) * kx, 1e-6),
    (H - PAD * 2) / Math.max(maxLat - minLat, 1e-6),
  );
  const project = ([la, lo]: [number, number]) => ({
    x: PAD + (lo - minLon) * kx * scale,
    y: H - PAD - (la - minLat) * scale,
  });
  // Label a place only if it is clear of the last one labelled (the Manali end is crowded).
  // The two ends first (they say which way the route runs), then the rest in order.
  const all = places(ids).map((p) => ({ name: p.name, ...project(p.at) }));
  const labels: typeof all = [];
  const ends = all.length > 1 ? [all[0], all[all.length - 1]] : all;
  for (const p of [...ends, ...all.slice(1, -1)])
    if (labels.every((l) => Math.hypot(l.x - p.x, l.y - p.y) > 20))
      labels.push(p);
  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="h-[270px] w-[150px] shrink-0"
      role="img"
      aria-label={`Route map of ${corridor.name}`}
    >
      {segs.map((s, i) => (
        <polyline
          key={s.id}
          points={s.points
            .map((p) => project(p))
            .map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`)
            .join(" ")}
          fill="none"
          stroke="currentColor"
          strokeWidth={3}
          strokeLinecap="round"
          className="text-glacier"
          opacity={i % 2 === 0 ? 0.95 : 0.55}
        />
      ))}
      {labels.map((l) => (
        <g key={l.name}>
          <circle cx={l.x} cy={l.y} r={3} className="fill-snow" />
          <text x={l.x + 8} y={l.y + 3.5} className="fill-muted" fontSize={10}>
            {l.name}
          </text>
        </g>
      ))}
    </svg>
  );
}

/** Every corridor as its own group, its stretches in driving order with the places on each. */
export function CorridorGroups({
  mapped = true,
  wide = false,
}: {
  mapped?: boolean;
  /** Stretches in several columns (the Home page), instead of one column beside the map. */
  wide?: boolean;
}) {
  return (
    <div className="space-y-5">
      {COVERAGE.map((corridor) => (
        <section key={corridor.id} aria-label={corridor.name}>
          <h3 className="text-[14px] font-semibold tracking-tight text-snow">
            {corridor.name}
          </h3>
          <div className="mt-3 flex gap-4">
            {mapped && <RouteMiniMap corridor={corridor} />}
            <ol
              className={`min-w-0 flex-1 ${
                wide
                  ? "grid content-start gap-x-6 gap-y-4 sm:grid-cols-2 xl:grid-cols-4"
                  : "space-y-2.5"
              }`}
            >
              {corridor.stretches.map((stretch) => (
                <li key={stretch.id}>
                  <p className="text-[11px] font-medium text-muted">
                    {stretch.name}
                  </p>
                  <p className="mt-0.5 flex flex-wrap gap-x-1.5 gap-y-1">
                    {stretch.places.map((place) => (
                      <span
                        key={place}
                        className="rounded-full px-2 py-px text-[12px] text-snow/90 ring-1 ring-inset ring-line-strong"
                      >
                        {place}
                      </span>
                    ))}
                  </p>
                </li>
              ))}
            </ol>
          </div>
        </section>
      ))}
    </div>
  );
}

export const OUTSIDE_NOTE =
  "Places outside this list are kept in your plan but not watched.";

/** "Where Pahadi Plan B watches": always open on wide screens, a toggle on narrow ones. */
export function CoveragePanel() {
  const [open, setOpen] = useState(false);
  return (
    <Card className="p-5" data-testid="coverage-panel">
      <button
        type="button"
        aria-expanded={open}
        aria-controls="coverage-body"
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center gap-2 text-left lg:pointer-events-none"
      >
        <MapPinned size={16} className="text-glacier" aria-hidden="true" />
        <h2 className="flex-1 text-[15px] font-semibold tracking-tight">
          Where Pahadi Plan B watches
        </h2>
        <ChevronDown
          size={16}
          className={`text-muted transition-transform lg:hidden ${open ? "rotate-180" : ""}`}
          aria-hidden="true"
        />
      </button>
      <div
        id="coverage-body"
        className={`${open ? "block" : "hidden"} mt-4 lg:block`}
      >
        <CorridorGroups />
        <p className="mt-4 border-t border-line pt-3 text-[12px] leading-snug text-muted">
          {OUTSIDE_NOTE}
        </p>
      </div>
    </Card>
  );
}

/** The same content as a dialog, opened from the review step's banner. */
export function CoverageSheet({ onClose }: { onClose: () => void }) {
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    close.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div
      className="fixed inset-0 z-[1000] grid place-items-center bg-night/80 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Where Pahadi Plan B watches"
        className="max-h-[90dvh] w-full max-w-[560px] overflow-y-auto rounded-card border border-line-strong bg-surface p-5 shadow-card"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-[16px] font-semibold tracking-tight">
            Where Pahadi Plan B watches
          </h2>
          <button
            ref={close}
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="grid size-8 place-items-center rounded-control text-muted hover:text-snow focus-visible:outline-2 focus-visible:outline-glacier"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
        <CorridorGroups />
        <p className="mt-4 border-t border-line pt-3 text-[12px] text-muted">
          {OUTSIDE_NOTE}
        </p>
      </div>
    </div>
  );
}
