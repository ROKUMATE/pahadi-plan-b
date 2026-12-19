import { Route, TriangleAlert } from "lucide-react";

/** The alert and Plan B as the family reads them. Used on the timeline and, with sample data,
 * as the product preview on the home page. */
export default function AlertCard({
  alert,
  planB,
  severity = "blocked",
  glow = false,
  className = "",
}: {
  alert: string;
  planB?: string | null;
  severity?: "blocked" | "watch";
  glow?: boolean;
  className?: string;
}) {
  const accent = severity === "blocked" ? "border-blocked" : "border-watch";
  const iconColor = severity === "blocked" ? "text-[#fb7185]" : "text-watch";
  return (
    <div
      className={`rounded-card border border-line bg-raised ${glow ? "shadow-alert" : "shadow-card"} ${className}`}
    >
      <div className={`border-l-2 ${accent} m-3 mb-0 pl-3`}>
        <p
          className={`mb-1 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] ${iconColor}`}
        >
          <TriangleAlert size={13} strokeWidth={2.4} aria-hidden="true" />
          Alert
        </p>
        <p className="text-[13.5px] leading-relaxed text-snow">{alert}</p>
      </div>
      {planB && (
        <div className="m-3 rounded-control border border-line bg-white/[0.025] p-3">
          <p className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-glacier">
            <Route size={13} strokeWidth={2.4} aria-hidden="true" />
            Plan B
          </p>
          <p className="text-[13.5px] leading-relaxed text-snow/90">{planB}</p>
        </div>
      )}
      {!planB && <div className="h-3" />}
    </div>
  );
}
