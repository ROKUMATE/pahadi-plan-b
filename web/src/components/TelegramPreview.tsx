import { Check, Mail, X } from "lucide-react";
import { segmentName, SEGMENT_ORDER } from "../lib/corridor";
import type { Decision, Draft, Trip } from "../types";
import Logo from "./Logo";

const IST = "Asia/Kolkata";
// Same words as BAND_WORD in agent/notify.py.
const WORD = { red: "avoid", amber: "caution", green: "clear" } as const;

/** The latest alert as the family sees it in Telegram (mirrors agent/notify.py). The hotel
 * address is not shown here: the page is public. */
export default function TelegramPreview({
  trip,
  decision,
  draft,
}: {
  trip: Trip;
  decision: Decision | null;
  draft?: Draft;
}) {
  if (!decision?.alert_text) {
    return (
      <p className="px-2 py-8 text-center text-[13px] text-muted">
        No alert has been sent for this trip yet.
      </p>
    );
  }
  const bad = Object.entries(decision.bands)
    .filter(([, b]) => b !== "green")
    .sort(([a], [b]) => SEGMENT_ORDER[a] - SEGMENT_ORDER[b]);
  const time = new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: IST,
  }).format(new Date(decision.at));
  const buttons = [
    { icon: Check, text: "Got it" },
    ...(draft ? [{ icon: Mail, text: "Ask hotel to adjust" }] : []),
    { icon: X, text: "Ignore" },
  ];
  return (
    <div className="mx-auto w-full max-w-[340px] rounded-[30px] border border-line-strong bg-[#0a1020] p-2 shadow-lift">
      <div className="overflow-hidden rounded-[24px] bg-[#0e1626]">
        <div className="flex items-center gap-2.5 border-b border-line bg-raised px-4 py-2.5">
          <span className="grid size-8 place-items-center rounded-full bg-night ring-1 ring-line-strong">
            <Logo size={18} />
          </span>
          <div className="leading-tight">
            <p className="text-[13px] font-semibold text-snow">Pahadi Plan B</p>
            <p className="text-[11px] text-muted">bot</p>
          </div>
        </div>
        <div className="space-y-1.5 bg-[radial-gradient(circle_at_30%_20%,rgb(125_211_252/0.06),transparent_60%)] p-3">
          <div className="rounded-2xl rounded-bl-md bg-raised px-3 py-2.5 text-[12.5px] leading-relaxed text-snow ring-1 ring-line">
            <p className="font-semibold">Road alert: {trip.label}</p>
            <p className="mt-1.5">{decision.alert_text}</p>
            {decision.plan_b && (
              <>
                <p className="mt-2 font-semibold">Plan B</p>
                <p>{decision.plan_b}</p>
              </>
            )}
            {bad.length > 0 && (
              <>
                <p className="mt-2 font-semibold">Segments</p>
                {bad.map(([seg, band]) => (
                  <p key={seg}>
                    {segmentName(seg)}: {WORD[band]}
                  </p>
                ))}
              </>
            )}
            {draft && (
              <p className="mt-2">
                I drafted a note to your hotel. Nothing is sent unless you tap
                “Ask hotel to adjust”.
              </p>
            )}
            <p className="mt-2 italic text-muted">
              Advisory only. Follow police and district administration
              instructions.
            </p>
            <p className="mt-1 text-right font-mono text-[10.5px] text-muted">
              {time}
            </p>
          </div>
          {buttons.map((b) => (
            <div
              key={b.text}
              className="flex items-center justify-center gap-1.5 rounded-xl bg-white/[0.06] py-2 text-[12.5px] font-medium text-snow ring-1 ring-line"
            >
              <b.icon size={13} aria-hidden="true" />
              {b.text}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
