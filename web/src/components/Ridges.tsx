/** Three hand-drawn Himalayan ridge silhouettes. ``background`` is the near-invisible page
 * texture (3–6% opacity); ``illustration`` is a brighter outlined version for empty states. */
const BACK =
  "M0 320V188l58-30 44 18 52-50 30 22 46-58 36 34 40-26 54-60 38 40 34-12 50 52 46-40 38 20 62-82 40 46 34-22 58 64 44-36 30 14 64-90 44 54 40-26 56 58 42-30 52 44 34-18 58 40 20-10V320Z";
const MIDDLE =
  "M0 320V232l64-24 46 20 60-48 42 26 38-34 56 30 44-18 52 40 58-46 48 30 40-46 60 36 50-22 46 34 56-48 54 32 40-30 60 42 48-26 50 30 44-14 68 28V320Z";
const FRONT =
  "M0 320V272l78-18 62 16 70-32 64 22 66-14 80 30 74-26 60 18 82-34 76 26 64-12 84 28 70-30 76 22 58-14 72 20 60-10V320Z";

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
        viewBox="0 0 1440 320"
        preserveAspectRatio="xMidYMax slice"
        className={className}
        aria-hidden="true"
      >
        <defs>
          <linearGradient id="ridge-fade" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#7dd3fc" stopOpacity="0.16" />
            <stop offset="1" stopColor="#7dd3fc" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path
          d={BACK}
          fill="url(#ridge-fade)"
          stroke="#7dd3fc"
          strokeOpacity="0.35"
          strokeWidth="1.5"
        />
        <path
          d={MIDDLE}
          fill="#0d1424"
          fillOpacity="0.85"
          stroke="#8b98ad"
          strokeOpacity="0.3"
          strokeWidth="1.5"
        />
        <path
          d={FRONT}
          fill="#0d1424"
          stroke="#8b98ad"
          strokeOpacity="0.22"
          strokeWidth="1.5"
        />
      </svg>
    );
  }
  return (
    <svg
      viewBox="0 0 1440 320"
      preserveAspectRatio="none"
      className={className}
      aria-hidden="true"
    >
      <path d={BACK} fill="#7dd3fc" fillOpacity="0.03" />
      <path d={MIDDLE} fill="#94a3b8" fillOpacity="0.045" />
      <path d={FRONT} fill="#e8eef7" fillOpacity="0.06" />
    </svg>
  );
}
