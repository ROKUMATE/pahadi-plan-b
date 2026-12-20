import {
  ArrowLeft,
  ArrowRight,
  Bell,
  Car,
  Check,
  ClipboardPaste,
  LoaderCircle,
  Mail,
  MapPinOff,
  Plus,
  Radar,
  ShieldCheck,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import {
  NotCoveredError,
  createTrip,
  getEmailStatus,
  parseItinerary,
} from "../api";
import { DEMO_TRIP } from "../components/Shell";
import {
  CorridorGroups,
  CoveragePanel,
  CoverageSheet,
} from "../components/Coverage";
import Snow from "../components/Snow";
import { Button, Card, Eyebrow, Skeleton } from "../components/ui";
import { toggleSegment } from "../lib/corridor";
import { fmtDay, plural } from "../lib/format";
import { toNewTrip } from "../lib/newTrip";
import { shortenLabel, visibleSegments } from "../lib/review";
import type { Coverage, EmailStatus, ParsedDay, Vehicle } from "../types";

export const SAMPLE =
  "Dec 26 drive Delhi to Manali\nDec 27 Sissu snow day\nDec 28 Solang\nDec 29 back to Delhi";

/** Examples in the guide: the demo trip, and one with a day off the corridor. */
export const EXAMPLES = [
  { title: "The demo trip", text: SAMPLE },
  {
    title: "Partly off the corridor",
    text: "26 Dec drive Delhi to Manali\n27 Dec day trip to Sissu\n28–29 Dec stay in Manali\n30 Dec Manali to Shimla\n31 Dec stay in Shimla",
  },
];

const RULES = [
  "One line per day, starting with the date (“26 Dec” or “2026-12-26”).",
  "Say where you go: “drive Delhi to Manali”, “day trip to Sissu”, “stay in Manali”.",
  "Use place names from the list. For a multi-day stay: “28–29 Dec stay in Manali”.",
  "Plains legs (Gwalior → Delhi) are fine. They show as not watched.",
];

function Guide({ onUse }: { onUse: (text: string) => void }) {
  return (
    <Card className="mt-4 p-5" data-testid="guide">
      <h2 className="text-[15px] font-semibold tracking-tight">
        How to write your itinerary
      </h2>
      <ul className="mt-3 space-y-1.5 text-[13px] leading-snug text-snow/90">
        {RULES.map((rule) => (
          <li key={rule} className="flex gap-2">
            <Check
              size={13}
              strokeWidth={3}
              className="mt-0.5 shrink-0 text-glacier"
              aria-hidden="true"
            />
            {rule}
          </li>
        ))}
      </ul>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        {EXAMPLES.map((ex) => (
          <div
            key={ex.title}
            className="flex flex-col rounded-control border border-line bg-night/50 p-3"
          >
            <p className="text-[12px] font-medium text-muted">{ex.title}</p>
            <pre className="mt-1.5 flex-1 whitespace-pre-wrap font-mono text-[12px] leading-relaxed text-snow/90">
              {ex.text}
            </pre>
            <Button
              variant="secondary"
              className="mt-3 self-start"
              onClick={() => onUse(ex.text)}
              aria-label={`Use this example: ${ex.title}`}
            >
              <ClipboardPaste size={14} aria-hidden="true" />
              Use this example
            </Button>
          </div>
        ))}
      </div>
    </Card>
  );
}

const MAX_DAYS = 30;
const STEPS = ["Paste", "Review", "Watch"] as const;

export function checkDays(days: ParsedDay[]): string | null {
  if (days.length === 0) return "Add at least one day.";
  const dates = days.map((d) => d.date);
  if (dates.some((d) => !d)) return "Every day needs a date.";
  if (new Set(dates).size !== dates.length)
    return "Two days share a date. Each date can be used once.";
  // A day with no road segment is fine (not on a monitored route), but the trip needs one.
  if (days.every((d) => d.segment_ids.length === 0))
    return "Pick at least one road segment on one day.";
  if (days.some((d) => !d.activity.trim()))
    return "Give every day a short activity.";
  return null;
}

const field =
  "h-10 w-full rounded-control border border-line-strong bg-night/70 px-3 text-sm text-snow placeholder:text-muted transition-colors focus:border-glacier/60 focus:outline-none focus:ring-2 focus:ring-glacier/20";
const label = "mb-1.5 block text-[12px] font-medium text-muted";

function Stepper({ step }: { step: number }) {
  return (
    <ol className="flex items-center gap-3" aria-label="Steps">
      {STEPS.map((name, i) => {
        const done = i < step;
        const current = i === step;
        return (
          <li
            key={name}
            className="flex items-center gap-3"
            aria-current={current ? "step" : undefined}
          >
            <span className="flex items-center gap-2">
              <span
                className={`grid size-6 place-items-center rounded-full font-mono text-[11px] ring-1 ring-inset transition-colors ${
                  done
                    ? "bg-glacier text-night ring-glacier"
                    : current
                      ? "bg-glacier/10 text-glacier ring-glacier/60"
                      : "text-muted ring-line-strong"
                }`}
              >
                {done ? (
                  <Check size={13} strokeWidth={3} aria-hidden="true" />
                ) : (
                  i + 1
                )}
              </span>
              <span
                className={`text-[13px] font-medium ${current || done ? "text-snow" : "text-muted"}`}
              >
                {name}
              </span>
            </span>
            {i < STEPS.length - 1 && (
              <span
                className={`h-px w-6 sm:w-10 ${done ? "bg-glacier/60" : "bg-line-strong"}`}
                aria-hidden="true"
              />
            )}
          </li>
        );
      })}
    </ol>
  );
}

export const SES_DEMO_NOTE =
  "Demo mode: AWS SES only sends to verified addresses, so the hotel email won't be sent. Use a verified address for the demo.";

/** Shown when none of the itinerary is on the Delhi–Manali–Atal Tunnel–Lahaul corridor. */
function NotCovered({
  message,
  places,
  onEdit,
  onDemo,
}: {
  message: string;
  places: string[];
  onEdit: () => void;
  onDemo: () => void;
}) {
  return (
    <Card className="mt-4 p-6" role="status" data-testid="not-covered">
      <div className="flex items-start gap-4">
        <span className="grid size-11 shrink-0 place-items-center rounded-full bg-watch/10 text-watch ring-1 ring-watch/30">
          <MapPinOff size={20} aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h2 className="font-display text-[26px] leading-tight">
            This route isn’t covered yet
          </h2>
          <p className="mt-2 text-[14px] leading-relaxed text-snow/90">
            {message}
          </p>
          {places.length > 0 && (
            <p className="mt-3 flex flex-wrap items-center gap-1.5 text-[12px] text-muted">
              Places we found:
              {places.map((p) => (
                <span
                  key={p}
                  className="rounded-full px-2.5 py-0.5 text-snow/90 ring-1 ring-inset ring-line-strong"
                >
                  {p}
                </span>
              ))}
            </p>
          )}
          <div className="mt-5 border-t border-line pt-4">
            <p className="mb-3 text-[12px] font-medium text-muted">
              Places we do watch
            </p>
            <CorridorGroups mapped={false} />
          </div>
          <div className="mt-5 flex flex-wrap gap-2">
            <Button onClick={onDemo}>
              <Radar size={15} aria-hidden="true" />
              Try the demo trip
            </Button>
            <Button variant="secondary" onClick={onEdit}>
              Edit my text
            </Button>
          </div>
        </div>
      </div>
    </Card>
  );
}

function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <p
      role="alert"
      className="rounded-control border border-blocked/30 bg-blocked/10 px-3 py-2 text-[13px] text-[#fda4af]"
    >
      {children}
    </p>
  );
}

const slide = {
  initial: { opacity: 0, x: 24 },
  animate: { opacity: 1, x: 0 },
  exit: { opacity: 0, x: -24 },
  transition: { duration: 0.3, ease: [0.22, 1, 0.36, 1] as const },
};

function Armed({
  days,
  segments,
  chat,
  onOpen,
}: {
  days: number;
  segments: number;
  chat: boolean;
  onOpen: () => void;
}) {
  const reduce = useReducedMotion();
  const lines = [
    `Trip saved · ${plural(days, "day")}`,
    `Watching ${plural(segments, "road segment")} every 30 minutes`,
    chat ? "Alerts go to your Telegram chat" : "Alerts show on your dashboard",
    "Hotel messages wait for your approval",
  ];
  return (
    <div className="flex flex-col items-center py-6 text-center">
      <div className="relative grid size-28 place-items-center">
        {!reduce &&
          [0, 1, 2].map((i) => (
            <motion.span
              key={i}
              className="absolute inset-0 rounded-full border border-glacier/40"
              initial={{ scale: 0.4, opacity: 0.8 }}
              animate={{ scale: 1.5, opacity: 0 }}
              transition={{
                duration: 2.4,
                delay: i * 0.8,
                repeat: Infinity,
                ease: "easeOut",
              }}
            />
          ))}
        <motion.span
          initial={{ scale: 0.6, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ type: "spring", stiffness: 260, damping: 18 }}
          className="grid size-16 place-items-center rounded-full bg-glacier/15 text-glacier ring-1 ring-glacier/50 shadow-[0_0_40px_-6px_rgb(125_211_252/0.6)]"
        >
          <ShieldCheck size={30} aria-hidden="true" />
        </motion.span>
      </div>
      <h2 className="mt-6 font-display text-[34px] leading-tight">
        Agent armed.
      </h2>
      <ul className="mt-5 space-y-2 text-left">
        {lines.map((line, i) => (
          <motion.li
            key={line}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.3 + i * 0.25 }}
            className="flex items-center gap-2.5 text-[14px] text-snow/90"
          >
            <span className="grid size-5 place-items-center rounded-full bg-clear/15 text-clear">
              <Check size={12} strokeWidth={3} aria-hidden="true" />
            </span>
            {line}
          </motion.li>
        ))}
      </ul>
      <Button size="lg" className="mt-8" onClick={onOpen}>
        Open the dashboard
        <ArrowRight size={16} aria-hidden="true" />
      </Button>
    </div>
  );
}

export default function Setup() {
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  const [text, setText] = useState("");
  const [parsing, setParsing] = useState(false);
  const [parseError, setParseError] = useState<string | null>(null);
  const [notCovered, setNotCovered] = useState<NotCoveredError | null>(null);
  // Days whose full road list is open ("Edit roads" / "Add roads manually"), by index.
  const [opened, setOpened] = useState<Set<number>>(new Set());
  const [sheet, setSheet] = useState(false);
  const [coverage, setCoverage] = useState<Coverage>("full");
  // The last answer, tagged with the address it was for: a stale answer never shows.
  const [checked, setChecked] = useState<{
    address: string;
    status: EmailStatus;
  } | null>(null);
  const [days, setDays] = useState<ParsedDay[]>([]);
  const [tripLabel, setTripLabel] = useState("");
  const [vehicle, setVehicle] = useState<Vehicle>("2wd");
  const [vehicleKnown, setVehicleKnown] = useState(true);
  const [chatId, setChatId] = useState(import.meta.env.VITE_DEMO_CHAT_ID ?? "");
  const [hotel, setHotel] = useState(
    import.meta.env.VITE_DEMO_HOTEL_EMAIL ?? "",
  );
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [createdId, setCreatedId] = useState<string | null>(null);

  const parse = async () => {
    setParsing(true);
    setParseError(null);
    setNotCovered(null);
    try {
      const result = await parseItinerary(text);
      setCoverage(result.coverage ?? "full");
      setDays(result.days);
      setOpened(new Set());
      setTripLabel(shortenLabel(result.label, result.days));
      setVehicle(result.vehicle ?? "2wd");
      setVehicleKnown(result.vehicle !== null);
      setStep(1);
    } catch (e) {
      if (e instanceof NotCoveredError) setNotCovered(e);
      else
        setParseError(
          e instanceof Error ? e.message : "Could not read that itinerary.",
        );
    } finally {
      setParsing(false);
    }
  };

  // The "not covered" card appears below the paste box: bring it into view.
  useEffect(() => {
    if (notCovered)
      document
        .querySelector('[data-testid="not-covered"]')
        ?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, [notCovered]);

  // Is the hotel address a verified SES identity? Checked as the user types (debounced).
  // Read-only: nothing is ever sent or verified from here.
  useEffect(() => {
    const address = hotel.trim();
    if (!address || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(address)) return;
    let stale = false;
    const timer = setTimeout(() => {
      getEmailStatus(address)
        .then((status) => !stale && setChecked({ address, status }))
        .catch(() => !stale && setChecked({ address, status: "unknown" }));
    }, 600);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [hotel]);

  const emailStatus =
    checked && checked.address === hotel.trim() ? checked.status : null;

  const update = (i: number, patch: Partial<ParsedDay>) =>
    setDays((cur) => cur.map((d, j) => (j === i ? { ...d, ...patch } : d)));

  const problem = checkDays(days);
  const sorted = [...days].sort((a, b) => a.date.localeCompare(b.date));
  const segmentCount = new Set(days.flatMap((d) => d.segment_ids)).size;

  const start = async () => {
    setCreating(true);
    setCreateError(null);
    try {
      const { trip } = await createTrip(
        toNewTrip({ label: tripLabel, vehicle, days, chatId, hotel }),
      );
      setCreatedId(trip.trip_id);
    } catch (e) {
      setCreateError(
        e instanceof Error ? e.message : "Could not create the trip.",
      );
    } finally {
      setCreating(false);
    }
  };

  useEffect(() => {
    if (!createdId) return;
    const timer = setTimeout(() => navigate(`/trip/${createdId}`), 3200);
    return () => clearTimeout(timer);
  }, [createdId, navigate]);

  return (
    <>
      <Snow />
      <div className="relative mx-auto max-w-[1080px] px-5 pb-20 pt-10">
        <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
          <div>
            <Eyebrow>New trip</Eyebrow>
            <h1 className="mt-2 font-display text-[44px] leading-none tracking-[-0.01em]">
              {createdId
                ? "Watching your trip"
                : step === 0
                  ? "Paste your itinerary"
                  : step === 1
                    ? "Check what we understood"
                    : "Ready to watch"}
            </h1>
          </div>
          <Stepper step={createdId ? STEPS.length : step} />
        </div>

        <AnimatePresence mode="wait">
          {step === 0 && (
            <motion.div
              key="paste"
              {...slide}
              className="grid gap-5 lg:grid-cols-[1fr_360px] lg:items-start"
            >
              <div className="min-w-0">
                <Card className="p-6">
                  <label htmlFor="itinerary" className={label}>
                    Your plan, in your own words. Dates and places in any
                    format.
                  </label>
                  <textarea
                    id="itinerary"
                    value={text}
                    maxLength={4000}
                    placeholder={SAMPLE}
                    onChange={(e) => setText(e.target.value)}
                    className={`${field} h-40 resize-y py-3 leading-relaxed`}
                  />
                  <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
                    <Button variant="ghost" onClick={() => setText(SAMPLE)}>
                      <ClipboardPaste size={15} aria-hidden="true" />
                      Use example itinerary
                    </Button>
                    <div className="flex items-center gap-3">
                      <span className="font-mono text-[12px] text-muted tabular">
                        {text.length} / 4000
                      </span>
                      <Button
                        onClick={() => void parse()}
                        disabled={parsing || !text.trim()}
                      >
                        {parsing ? (
                          <LoaderCircle
                            size={15}
                            className="motion-safe:animate-spin"
                            aria-hidden="true"
                          />
                        ) : (
                          <Radar size={15} aria-hidden="true" />
                        )}
                        {parsing ? "Reading your plan…" : "Read itinerary"}
                      </Button>
                    </div>
                  </div>
                  {parseError && (
                    <div className="mt-4">
                      <ErrorNote>{parseError}</ErrorNote>
                    </div>
                  )}
                </Card>
                {notCovered && (
                  <NotCovered
                    message={notCovered.message}
                    places={notCovered.places}
                    onEdit={() => setNotCovered(null)}
                    onDemo={() => navigate(`/trip/${DEMO_TRIP}`)}
                  />
                )}
                {parsing && (
                  <div className="mt-4 space-y-3" aria-hidden="true">
                    {[0, 1, 2].map((i) => (
                      <Skeleton key={i} className="h-16 w-full" />
                    ))}
                  </div>
                )}
                <p className="mt-5 text-[13px] text-muted">
                  Nothing is saved until the last step. Our model only proposes
                  days: you check every one.
                </p>
                <Guide onUse={setText} />
              </div>
              <div>
                <CoveragePanel />
              </div>
            </motion.div>
          )}

          {step === 1 && (
            <motion.div
              key="review"
              {...slide}
              className="grid gap-5 lg:grid-cols-[1fr_320px]"
            >
              <div className="space-y-3">
                {coverage === "partial" && (
                  <p
                    role="status"
                    className="flex items-start gap-2 rounded-control border border-watch/30 bg-watch/10 px-3 py-2 text-[13px] text-snow/90"
                  >
                    <TriangleAlert
                      size={15}
                      className="mt-0.5 shrink-0 text-watch"
                      aria-hidden="true"
                    />
                    <span>
                      {plural(
                        days.filter((d) => d.segment_ids.length > 0).length,
                        "day",
                      )}{" "}
                      of {days.length} are on the monitored corridor. The rest
                      are kept in your plan, greyed out, and aren’t watched.{" "}
                      <button
                        type="button"
                        onClick={() => setSheet(true)}
                        className="font-medium text-glacier underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-glacier"
                      >
                        See covered places
                      </button>
                    </span>
                  </p>
                )}
                {days.map((day, i) => (
                  <Card
                    key={i}
                    className={`p-4 ${day.segment_ids.length === 0 ? "opacity-60" : ""}`}
                    data-unmonitored={day.segment_ids.length === 0}
                  >
                    <div className="grid gap-3 sm:grid-cols-[170px_1fr_auto] sm:items-end">
                      <div>
                        <label className={label} htmlFor={`date-${i}`}>
                          Day {i + 1}
                        </label>
                        <input
                          id={`date-${i}`}
                          type="date"
                          value={day.date}
                          onChange={(e) => update(i, { date: e.target.value })}
                          className={`${field} font-mono tabular`}
                        />
                      </div>
                      <div>
                        <label className={label} htmlFor={`act-${i}`}>
                          Activity
                        </label>
                        <input
                          id={`act-${i}`}
                          value={day.activity}
                          maxLength={300}
                          onChange={(e) =>
                            update(i, { activity: e.target.value })
                          }
                          className={field}
                        />
                      </div>
                      <Button
                        variant="ghost"
                        className="!px-2.5"
                        onClick={() => {
                          setDays((cur) => cur.filter((_, j) => j !== i));
                          setOpened(
                            (cur) =>
                              new Set(
                                [...cur]
                                  .filter((j) => j !== i)
                                  .map((j) => (j > i ? j - 1 : j)),
                              ),
                          );
                        }}
                        aria-label={`Remove day ${i + 1}`}
                      >
                        <Trash2 size={16} aria-hidden="true" />
                      </Button>
                    </div>
                    <fieldset className="mt-3">
                      <legend className="sr-only">Roads driven this day</legend>
                      <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1">
                        <span className="text-[12px] font-medium text-muted">
                          Roads driven this day
                        </span>
                        {day.segment_ids.length === 0 && (
                          <span className="text-[12px] text-watch">
                            {day.note || "Not on a monitored route"}
                          </span>
                        )}
                        <button
                          type="button"
                          aria-expanded={opened.has(i)}
                          onClick={() =>
                            setOpened((cur) => {
                              const next = new Set(cur);
                              if (!next.delete(i)) next.add(i);
                              return next;
                            })
                          }
                          className="ml-auto rounded-md text-[12px] font-medium text-glacier underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-glacier"
                        >
                          {opened.has(i)
                            ? "Done"
                            : day.segment_ids.length === 0
                              ? "Add roads manually"
                              : "Edit roads"}
                        </button>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {visibleSegments(day, opened.has(i)).map((seg) => {
                          const on = day.segment_ids.includes(seg.id);
                          return (
                            <button
                              type="button"
                              key={seg.id}
                              aria-pressed={on}
                              onClick={() =>
                                update(i, {
                                  segment_ids: toggleSegment(
                                    day.segment_ids,
                                    seg.id,
                                  ),
                                })
                              }
                              className={`inline-flex h-7 items-center gap-1 rounded-full px-2.5 text-[12px] ring-1 ring-inset transition-colors ${
                                on
                                  ? "bg-glacier/12 font-medium text-glacier ring-glacier/45"
                                  : "text-muted ring-line-strong hover:text-snow hover:ring-glacier/30"
                              }`}
                            >
                              {on && (
                                <Check
                                  size={12}
                                  strokeWidth={3}
                                  aria-hidden="true"
                                />
                              )}
                              {seg.name}
                            </button>
                          );
                        })}
                      </div>
                    </fieldset>
                  </Card>
                ))}
                <Button
                  variant="secondary"
                  disabled={days.length >= MAX_DAYS}
                  onClick={() =>
                    setDays((cur) => [
                      ...cur,
                      { date: "", segment_ids: [], activity: "" },
                    ])
                  }
                >
                  <Plus size={15} aria-hidden="true" />
                  Add a day
                </Button>
              </div>

              <div className="lg:sticky lg:top-6 lg:self-start">
                <Card className="space-y-4 p-5">
                  <div>
                    <label className={label} htmlFor="label">
                      Trip name
                    </label>
                    <input
                      id="label"
                      value={tripLabel}
                      maxLength={120}
                      onChange={(e) => setTripLabel(e.target.value)}
                      className={field}
                    />
                  </div>
                  <fieldset>
                    <legend className={label}>Vehicle</legend>
                    <div className="grid grid-cols-2 rounded-control border border-line-strong bg-night/70 p-1">
                      {(["2wd", "4x4"] as Vehicle[]).map((v) => (
                        <label
                          key={v}
                          className={`flex h-8 cursor-pointer items-center justify-center gap-1.5 rounded-[7px] text-[13px] font-medium transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-glacier ${
                            vehicle === v
                              ? "bg-raised text-snow shadow-card ring-1 ring-line-strong"
                              : "text-muted hover:text-snow"
                          }`}
                        >
                          <input
                            type="radio"
                            name="vehicle"
                            value={v}
                            checked={vehicle === v}
                            onChange={() => {
                              setVehicle(v);
                              setVehicleKnown(true);
                            }}
                            className="sr-only"
                          />
                          <Car size={14} aria-hidden="true" />
                          {v === "2wd" ? "2WD" : "4x4"}
                        </label>
                      ))}
                    </div>
                    {!vehicleKnown && (
                      <p className="mt-1.5 text-[12px] text-muted">
                        Your text didn't say. 2WD assumed.
                      </p>
                    )}
                  </fieldset>
                  <div>
                    <label className={label} htmlFor="chat">
                      Telegram chat id
                    </label>
                    <input
                      id="chat"
                      value={chatId}
                      inputMode="numeric"
                      placeholder="Optional"
                      onChange={(e) => setChatId(e.target.value)}
                      className={`${field} font-mono`}
                    />
                  </div>
                  <div>
                    <label className={label} htmlFor="hotel">
                      Hotel email
                    </label>
                    <input
                      id="hotel"
                      type="email"
                      value={hotel}
                      placeholder="Optional"
                      onChange={(e) => setHotel(e.target.value)}
                      className={field}
                    />
                    {emailStatus === "unverified" ? (
                      <p
                        role="status"
                        data-testid="ses-demo-note"
                        className="mt-1.5 text-[12px] leading-snug text-watch"
                      >
                        {SES_DEMO_NOTE}
                      </p>
                    ) : (
                      <p className="mt-1.5 text-[12px] text-muted">
                        Only used after you approve a request.
                      </p>
                    )}
                  </div>
                  {problem && <ErrorNote>{problem}</ErrorNote>}
                  <div className="flex gap-2 pt-1">
                    <Button
                      variant="secondary"
                      onClick={() => setStep(0)}
                      aria-label="Back to paste"
                    >
                      <ArrowLeft size={15} aria-hidden="true" />
                    </Button>
                    <Button
                      className="flex-1"
                      disabled={!!problem}
                      onClick={() => setStep(2)}
                    >
                      Continue
                      <ArrowRight size={15} aria-hidden="true" />
                    </Button>
                  </div>
                </Card>
              </div>
            </motion.div>
          )}

          {step === 2 && (
            <motion.div key="watch" {...slide}>
              <Card className="mx-auto max-w-[620px] p-7">
                {createdId ? (
                  <Armed
                    days={days.length}
                    segments={segmentCount}
                    chat={!!chatId.trim()}
                    onOpen={() => navigate(`/trip/${createdId}`)}
                  />
                ) : (
                  <>
                    <p className="font-display text-[28px] leading-tight">
                      {tripLabel || "My winter trip"}
                    </p>
                    <p className="mt-1 font-mono text-[13px] text-muted tabular">
                      {sorted.length > 0 &&
                        `${fmtDay(sorted[0].date)} → ${fmtDay(sorted[sorted.length - 1].date)}`}{" "}
                      · {vehicle === "4x4" ? "4x4" : "2WD car"}
                    </p>
                    <ul className="mt-6 divide-y divide-line border-y border-line">
                      {[
                        [
                          Radar,
                          `Watches ${plural(segmentCount, "road segment")} every 30 minutes`,
                        ],
                        [
                          Bell,
                          chatId.trim()
                            ? "Telegram alerts with a Plan B"
                            : "Alerts on your dashboard (no Telegram chat set)",
                        ],
                        [
                          Mail,
                          hotel.trim()
                            ? emailStatus === "unverified"
                              ? "Hotel email won't send: address not verified (demo mode)"
                              : "Hotel requests wait for your tap before sending"
                            : "No hotel email: requests go to the demo inbox",
                        ],
                      ].map(([Icon, text]) => {
                        const I = Icon as typeof Radar;
                        return (
                          <li
                            key={text as string}
                            className="flex items-center gap-3 py-3 text-[14px] text-snow/90"
                          >
                            <I
                              size={16}
                              className="text-glacier"
                              aria-hidden="true"
                            />
                            {text as string}
                          </li>
                        );
                      })}
                    </ul>
                    {createError && (
                      <div className="mt-4">
                        <ErrorNote>{createError}</ErrorNote>
                      </div>
                    )}
                    <div className="mt-6 flex items-center justify-between gap-3">
                      <Button variant="ghost" onClick={() => setStep(1)}>
                        <ArrowLeft size={15} aria-hidden="true" />
                        Back
                      </Button>
                      <Button
                        size="lg"
                        onClick={() => void start()}
                        disabled={creating}
                      >
                        {creating ? (
                          <LoaderCircle
                            size={16}
                            className="motion-safe:animate-spin"
                            aria-hidden="true"
                          />
                        ) : (
                          <ShieldCheck size={16} aria-hidden="true" />
                        )}
                        {creating ? "Arming the agent…" : "Start watching"}
                      </Button>
                    </div>
                  </>
                )}
              </Card>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
      {sheet && <CoverageSheet onClose={() => setSheet(false)} />}
    </>
  );
}
