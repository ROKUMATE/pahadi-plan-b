import type { CSSProperties } from "react";
import { useReducedMotion } from "motion/react";

// Deterministic "random" so the layout is stable between renders.
function rand(seed: number): number {
  const x = Math.sin(seed * 9301 + 49297) * 233280;
  return x - Math.floor(x);
}

const FLAKES = Array.from({ length: 36 }, (_, i) => ({
  left: rand(i + 1) * 100,
  size: 1 + rand(i + 50) * 2.2,
  duration: 14 + rand(i + 100) * 16,
  delay: -rand(i + 150) * 30,
  opacity: 0.1 + rand(i + 200) * 0.25,
  drift: (rand(i + 250) - 0.5) * 80,
}));

/** A slow, sparse snowfall (≤ 40 flakes, opacity ≤ 0.35). Off with reduced motion. */
export default function Snow() {
  const reduce = useReducedMotion();
  if (reduce) return null;
  return (
    <div
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden"
      aria-hidden="true"
    >
      {FLAKES.map((f, i) => (
        <span
          key={i}
          className="flake"
          style={
            {
              left: `${f.left}%`,
              width: f.size,
              height: f.size,
              opacity: f.opacity,
              animationDuration: `${f.duration}s`,
              animationDelay: `${f.delay}s`,
              "--drift": `${f.drift}px`,
            } as CSSProperties
          }
        />
      ))}
    </div>
  );
}
