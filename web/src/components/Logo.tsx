/** A peak inside a watch ring. */
export default function Logo({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <circle
        cx="16"
        cy="16"
        r="14.5"
        fill="none"
        stroke="#7dd3fc"
        strokeOpacity="0.55"
        strokeWidth="1.5"
      />
      <path d="M6.5 22.5 13 12l3.6 5.4 2.4-3.4 6.5 8.5z" fill="#e8eef7" />
      <path d="m13 12 1.9 2.9-1.9-.9-1.8.9z" fill="#7dd3fc" />
    </svg>
  );
}
