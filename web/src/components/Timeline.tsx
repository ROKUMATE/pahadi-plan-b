import {
  Check,
  ChevronDown,
  Clock,
  CloudSnow,
  FileText,
  Gauge,
  Globe,
  History,
  Mail,
  Newspaper,
  RotateCcw,
  Search,
  Send,
  ShieldCheck,
  TriangleAlert,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { segmentName, SEGMENT_ORDER } from "../lib/corridor";
import type { FeedItem } from "../lib/feed";
import { plural } from "../lib/format";
import { runStepItems } from "../lib/steps";
import type { StepKind } from "../lib/steps";
import { whyLine } from "../lib/why";
import type { Decision, Draft, DraftStatus, RunRecord } from "../types";
import AlertCard from "./AlertCard";
import BandChip from "./BandChip";

const STEP_ICON: Record<StepKind, LucideIcon> = {
  search: Search,
  read: FileText,
  browse: Globe,
  score: Gauge,
  send: Send,
  mail: Mail,
};

const TRIGGER: Record<
  RunRecord["trigger"],
  { label: string; icon: LucideIcon; tone: string }
> = {
  replay: {
    label: "Replay",
    icon: RotateCcw,
    tone: "text-glacier bg-glacier/10 ring-glacier/30",
  },
  news: {
    label: "News",
    icon: Newspaper,
    tone: "text-snow/90 bg-white/[0.05] ring-line-strong",
  },
  weather: {
    label: "Weather",
    icon: CloudSnow,
    tone: "text-snow/90 bg-white/[0.05] ring-line-strong",
  },
  manual: {
    label: "Manual",
    icon: Search,
    tone: "text-snow/90 bg-white/[0.05] ring-line-strong",
  },
};

const DRAFT: Record<
  DraftStatus,
  { label: string; icon: LucideIcon; tone: string }
> = {
  PENDING: {
    label: "Waiting for your approval",
    icon: Clock,
    tone: "text-watch bg-watch/10 ring-watch/30",
  },
  SENT: {
    label: "Sent",
    icon: Check,
    tone: "text-clear bg-clear/10 ring-clear/30",
  },
  IGNORED: {
    label: "Ignored",
    icon: X,
    tone: "text-muted bg-white/[0.04] ring-line-strong",
  },
  FAILED: {
    label: "Failed",
    icon: TriangleAlert,
    tone: "text-blocked bg-blocked/10 ring-blocked/30",
  },
};

const IST = "Asia/Kolkata";
const clock = (iso: string) =>
  new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: IST,
  }).format(new Date(iso));
const day = (iso: string) =>
  new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: IST,
  }).format(new Date(iso));

function Badge({
  icon: Icon,
  label,
  tone,
}: {
  icon: LucideIcon;
  label: string;
  tone: string;
}) {
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${tone}`}
    >
      <Icon size={11} strokeWidth={2.4} aria-hidden="true" />
      {label}
    </span>
  );
}

function Stepper({
  run,
  draftStatus,
}: {
  run: RunRecord;
  draftStatus?: DraftStatus;
}) {
  const items = runStepItems(run, draftStatus);
  return (
    <ol aria-label="What the agent did" className="relative">
      {items.map((item, i) => {
        const Icon = item.warn ? TriangleAlert : STEP_ICON[item.kind];
        return (
          <li
            key={i}
            className="relative flex items-start gap-3 pb-2 last:pb-0"
          >
            {i < items.length - 1 && (
              <span
                className="absolute left-[11px] top-6 h-[calc(100%-18px)] w-px bg-line-strong"
                aria-hidden="true"
              />
            )}
            <span
              className={`relative grid size-[23px] shrink-0 place-items-center rounded-full border bg-raised ${
                item.warn
                  ? "border-watch/50 text-watch"
                  : "border-line-strong text-glacier"
              }`}
            >
              <Icon size={12} strokeWidth={2.2} aria-hidden="true" />
            </span>
            <span className="pt-[3px] text-[13px] leading-snug text-snow/90">
              {item.text}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function DraftRow({ draft }: { draft: Draft }) {
  const badge = DRAFT[draft.status];
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 rounded-control border border-line bg-white/[0.02] px-3 py-2">
      <span className="flex min-w-0 items-center gap-2 text-[13px] text-snow/90">
        <Mail size={14} className="shrink-0 text-muted" aria-hidden="true" />
        <span className="truncate" title={draft.subject}>
          Hotel request: {draft.subject}
        </span>
      </span>
      <Badge {...badge} />
      {draft.status === "FAILED" && draft.status_reason && (
        <p className="basis-full text-[12px] text-[#fda4af]">
          Couldn’t send: {draft.status_reason}
        </p>
      )}
    </div>
  );
}

function Why({ run, decision }: { run?: RunRecord; decision?: Decision }) {
  const [open, setOpen] = useState(false);
  const bad = Object.entries(decision?.bands ?? {})
    .filter(([, b]) => b !== "green")
    .sort(([a], [b]) => SEGMENT_ORDER[a] - SEGMENT_ORDER[b]);
  const skipped = run?.items_rejected ?? [];
  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="inline-flex items-center gap-1 rounded-md text-[12px] font-medium text-muted transition-colors hover:text-snow"
      >
        <ChevronDown
          size={14}
          className={`transition-transform ${open ? "rotate-180" : ""}`}
          aria-hidden="true"
        />
        Why
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.22 }}
            className="overflow-hidden"
          >
            <ul className="mt-2 space-y-1.5 border-l border-line-strong pl-3 text-[12.5px] leading-snug text-muted">
              {bad.map(([seg, band]) => (
                <li
                  key={seg}
                  className="flex flex-wrap items-center gap-x-2 gap-y-1"
                >
                  <BandChip band={band} size="xs" />
                  <span className="text-snow/90">{segmentName(seg)}</span>
                  <span>{whyLine(seg, decision ?? null)}</span>
                </li>
              ))}
              {skipped.map((s) => (
                <li key={s.title}>
                  Skipped “{s.title}”: {s.reason}
                </li>
              ))}
              {(run?.plan_notes ?? []).map((note) => (
                <li
                  key={note}
                  className="flex items-start gap-1.5 text-snow/90"
                >
                  <ShieldCheck
                    size={13}
                    className="mt-0.5 shrink-0 text-glacier"
                    aria-hidden="true"
                  />
                  {note}
                </li>
              ))}
              {bad.length === 0 && skipped.length === 0 && (
                <li>Nothing on the road changed enough to act on.</li>
              )}
              {run && (
                <li className="font-mono text-[11.5px] text-muted">
                  {plural(run.signals_saved, "road signal")} · plan by{" "}
                  {run.plan_source === "fallback"
                    ? "safe template"
                    : run.plan_source
                      ? "planning model"
                      : "none needed"}{" "}
                  ·{" "}
                  {(run.tokens.input + run.tokens.output).toLocaleString(
                    "en-US",
                  )}{" "}
                  tokens
                </li>
              )}
            </ul>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function RunCard({ item, active }: { item: FeedItem; active: boolean }) {
  const { run, decision, draft } = item;
  const blocked = Object.values(decision?.bands ?? run?.bands ?? {}).includes(
    "red",
  );
  const trigger = run ? TRIGGER[run.trigger] : null;
  return (
    <article className="rounded-card border border-line bg-surface p-4 shadow-card">
      <header className="mb-3 flex items-center gap-2.5">
        <span className="font-mono text-[15px] font-medium text-snow tabular">
          {clock(item.at)}
        </span>
        <span className="text-[12px] text-muted">{day(item.at)}</span>
        <span className="ml-auto flex items-center gap-2">
          {trigger ? (
            <Badge {...trigger} />
          ) : (
            <Badge
              icon={History}
              label={decision ? "Earlier decision" : "Hotel request"}
              tone="text-muted bg-white/[0.04] ring-line-strong"
            />
          )}
          {run && (
            <span className="font-mono text-[11.5px] text-muted tabular">
              {(run.duration_ms / 1000).toFixed(1)} s
            </span>
          )}
        </span>
      </header>
      <div className="space-y-3">
        {run && <Stepper run={run} draftStatus={draft?.status} />}
        {decision?.alert_text && (
          <AlertCard
            alert={decision.alert_text}
            planB={decision.plan_b}
            severity={blocked ? "blocked" : "watch"}
            glow={active && blocked}
          />
        )}
        {draft && <DraftRow draft={draft} />}
        {(run || decision) && <Why run={run} decision={decision} />}
      </div>
    </article>
  );
}

/** Agent activity, newest first. The newest card slides in when a run lands. */
export default function Timeline({ items }: { items: FeedItem[] }) {
  const activeKey = items.find((i) => i.decision?.alert_text)?.key;
  return (
    <ol aria-label="Agent activity, newest first" className="space-y-3">
      <AnimatePresence initial={false}>
        {items.map((item) => (
          <motion.li
            key={item.key}
            layout
            initial={{ opacity: 0, y: -16, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
          >
            <RunCard
              item={item}
              active={item.key === activeKey && item.key === items[0].key}
            />
          </motion.li>
        ))}
      </AnimatePresence>
    </ol>
  );
}
