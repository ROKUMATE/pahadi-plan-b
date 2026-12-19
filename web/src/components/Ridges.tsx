/** Three Himalayan ridge silhouettes, drawn from seeded peak lists so they always span the full
 * 1440-wide viewBox. ``background`` is the near-invisible page texture (3–6% opacity);
 * ``illustration`` is a brighter outlined version for empty states. */

const W = 1440;
const H = 320;

function rand(seed: number): number {
  const x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453;
  return x - Math.floor(x);
}

/** A jagged ridge line: alternating peaks and saddles every ``step`` px (± jitter). */
function ridge(seed: number, base: number, amp: number, step: number): string {
  const pts: [number, number][] = [[0, base + amp * 0.2]];
  let x = 0;
  let i = 0;
  while (x < W) {
    x = Math.min(W, x + step * (0.6 + rand(seed + i) * 0.8));
    const peak = i % 2 === 0;
    const lift = peak
      ? amp * (0.45 + rand(seed + i + 99) * 0.55)
      : amp * rand(seed + i + 7) * 0.3;
    pts.push([Math.round(x), Math.round(base - lift)]);
    i += 1;
  }
  return `M0 ${H} ${pts.map(([px, py]) => `L${px} ${py}`).join(" ")} L${W} ${H} Z`;
}

const BACK = ridge(3, 170, 120, 46);
const MIDDLE = ridge(41, 225, 70, 52);
const FRONT = ridge(97, 272, 34, 70);

export default function Ridges({
  variant = "background",
  className = "",
}: {
  variant?: "background" | "illustration";
  className?: string;
}) {
  if (variant === "illustration") {
    return (
      <svg
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="xMidYMax slice"
        className={className}
        aria-hidden="true"
      >
        <defs>
          <linearGradient id="ridge-glow" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#7dd3fc" stopOpacity="0.14" />
            <stop offset="1" stopColor="#7dd3fc" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path
          d={BACK}
          fill="url(#ridge-glow)"
          stroke="#7dd3fc"
          strokeOpacity="0.4"
          strokeWidth="1.5"
        />
        <path
          d={MIDDLE}
          fill="#0d1424"
          fillOpacity="0.9"
          stroke="#8b98ad"
          strokeOpacity="0.32"
          strokeWidth="1.5"
        />
        <path
          d={FRONT}
          fill="#0d1424"
          stroke="#8b98ad"
          strokeOpacity="0.24"
          strokeWidth="1.5"
        />
      </svg>
    );
  }
  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      preserveAspectRatio="none"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="ridge-fade" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff" stopOpacity="1" />
          <stop offset="1" stopColor="#fff" stopOpacity="0.25" />
        </linearGradient>
        <mask id="ridge-mask">
          <rect width={W} height={H} fill="url(#ridge-fade)" />
        </mask>
      </defs>
      <g mask="url(#ridge-mask)">
        <path d={BACK} fill="#7dd3fc" fillOpacity="0.03" />
        <path d={MIDDLE} fill="#94a3b8" fillOpacity="0.045" />
        <path d={FRONT} fill="#cbd5e1" fillOpacity="0.05" />
      </g>
    </svg>
  );
}
