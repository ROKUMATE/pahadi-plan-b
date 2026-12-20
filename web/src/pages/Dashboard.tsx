import {
  Car,
  Clock,
  MessageCircle,
  Play,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { ApiError, MOCK, getTimeline, getTrip, postReplay } from "../api";
import { BAND_ICON } from "../components/BandChip";
import DayStrip from "../components/DayStrip";
import LiveIndicator, { NextCheck } from "../components/LiveIndicator";
import Ridges from "../components/Ridges";
import TelegramPreview from "../components/TelegramPreview";
import Timeline from "../components/Timeline";
import Toast from "../components/Toast";
import TripMap from "../components/TripMap";
import { Button, Card, LinkButton, Pill, Skeleton } from "../components/ui";
import { BAND_COLOR, BAND_LABEL, BAND_TEXT, bandCounts } from "../lib/bands";
import { usedSegmentIds } from "../lib/corridor";
import { buildFeed, latestRunAt } from "../lib/feed";
import { fmtDay } from "../lib/format";
import { since } from "../lib/tick";
import { usePolling } from "../lib/usePolling";
import { useNow } from "../lib/useNow";
import type { Band, Decision, Entry, TripResponse } from "../types";

const FAST_MS = 5_000;
const SLOW_MS = 60_000;
const FAST_WINDOW_MS = 120_000;

interface Replay {
  baseline: number;
  until: number;
}

interface ToastState {
  text: string;
  busy?: boolean;
}

function LastChecked({ at }: { at: number }) {
  const now = useNow(30_000);
  return <>{at ? since(now, at) : "never"}</>;
}

function StatStrip({
  decision,
  lastAt,
  used,
}: {
  decision: Decision | null;
  lastAt: number;
  used: ReadonlySet<string>;
}) {
  // Only the roads this trip uses: the decision scores the whole corridor.
  const mine = Object.fromEntries(
    Object.entries(decision?.bands ?? {}).filter(([id]) => used.has(id)),
  );
  const counts = bandCounts(mine);
  const unscored = used.size - Object.keys(mine).length;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      {(["green", "amber", "red"] as Band[]).map((band) => {
        const Icon = BAND_ICON[band];
        const n = counts[band];
        return (
          <Card key={band} className="flex items-center gap-3 px-3.5 py-2">
            <Icon
              size={16}
              style={{ color: BAND_COLOR[band] }}
              aria-hidden="true"
            />
            <span className="text-[13px] text-muted">{BAND_LABEL[band]}</span>
            <span
              className="ml-auto font-mono text-[18px] font-medium tabular"
              style={{ color: n > 0 ? BAND_TEXT[band] : undefined }}
            >
              {n}
            </span>
          </Card>
        );
      })}
      <Card className="flex items-center gap-3 px-3.5 py-2">
        <Clock size={16} className="text-glacier" aria-hidden="true" />
        <span className="whitespace-nowrap text-[13px] text-muted">
          <span className="sm:hidden">Checked</span>
          <span className="hidden sm:inline">Last checked</span>
        </span>
        <span className="ml-auto whitespace-nowrap text-right text-[13px] font-medium text-snow">
          <LastChecked at={lastAt} />
          {unscored > 0 && decision && (
            <span className="sr-only">, {unscored} segments not scored</span>
          )}
        </span>
      </Card>
    </div>
  );
}

function EmptyTimeline({
  onReplay,
  busy,
}: {
  onReplay: () => void;
  busy: boolean;
}) {
  return (
    <div className="relative flex h-full min-h-[300px] flex-col items-center justify-center overflow-hidden rounded-card border border-line bg-surface px-8 text-center shadow-card">
      <Ridges
        variant="illustration"
        className="absolute inset-x-0 bottom-0 h-40 w-full"
      />
      <div className="relative -mt-16">
        <p className="font-display text-[26px] leading-tight text-snow">
          All quiet so far.
        </p>
        <p className="mx-auto mt-3 max-w-[330px] text-[14px] leading-relaxed text-muted">
          The agent hasn’t checked this trip yet. Next check in <NextCheck />,
          or replay a real closure now.
        </p>
        <Button className="mt-5" onClick={onReplay} disabled={busy}>
          <Play size={14} aria-hidden="true" />
          Replay Dec 5 closure
        </Button>
      </div>
    </div>
  );
}

function DashboardSkeleton() {
  return (
    <div
      className="mx-auto flex h-full max-w-[1280px] flex-col gap-3 px-5 py-4"
      aria-busy="true"
      aria-label="Loading trip"
    >
      <div className="flex items-center justify-between">
        <div className="space-y-2">
          <Skeleton className="h-7 w-80" />
          <Skeleton className="h-4 w-56" />
        </div>
        <Skeleton className="h-10 w-48" />
      </div>
      <div className="grid grid-cols-4 gap-2">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-11" />
        ))}
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] gap-3 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Skeleton className="h-[420px] rounded-card lg:h-full" />
        <div className="space-y-3">
          <Skeleton className="h-56 rounded-card" />
          <Skeleton className="h-40 rounded-card" />
        </div>
      </div>
    </div>
  );
}

function Problem({
  title,
  body,
  action,
}: {
  title: string;
  body: string;
  action: React.ReactNode;
}) {
  return (
    <div className="relative mx-auto flex max-w-[1280px] justify-center px-5 py-20">
      <Card className="relative w-full max-w-[520px] overflow-hidden p-8 pb-28 text-center">
        <Ridges
          variant="illustration"
          className="absolute inset-x-0 bottom-0 h-28 w-full"
        />
        <h1 className="font-display text-[32px] leading-tight">{title}</h1>
        <p className="mt-3 text-[14px] leading-relaxed text-muted">{body}</p>
        <div className="relative mt-6 flex justify-center">{action}</div>
      </Card>
    </div>
  );
}

export default function Dashboard() {
  const { id = "" } = useParams();
  const [data, setData] = useState<TripResponse | null>(null);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [loading, setLoading] = useState(true);
  const [replay, setReplay] = useState<Replay | null>(null);
  const [landed, setLanded] = useState(false);
  const [toast, setToast] = useState<ToastState | null>(null);
  const [hint, setHint] = useState<string | null>(null);
  const [preview, setPreview] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [trip, timeline] = await Promise.all([
        getTrip(id),
        getTimeline(id),
      ]);
      setData(trip);
      setEntries(timeline.entries);
      setError(null);
      setNotFound(false);
      return timeline.entries;
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) setNotFound(true);
      else setError(e instanceof Error ? e.message : "Something went wrong.");
      return null;
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLoading(true);
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!toast || toast.busy) return;
    const timer = setTimeout(() => setToast(null), 6_000);
    return () => clearTimeout(timer);
  }, [toast]);

  const tick = useCallback(async () => {
    const latest = await refresh();
    if (!replay || !latest) return;
    if (latestRunAt(latest) > replay.baseline) {
      const run = latest.find(
        (e) => e.kind === "run" && new Date(e.at).getTime() > replay.baseline,
      );
      setReplay(null);
      setLanded(true);
      if (run && run.kind === "run" && !run.alerted && !run.changed) {
        setToast({
          text: "The agent finished checking: nothing new to alert.",
        });
        setHint(
          "Already alerted for this state — reset the demo to replay again.",
        );
      } else {
        setToast({
          text:
            run?.kind === "run" && run.alerted
              ? "Alert sent on Telegram."
              : "The agent finished checking.",
        });
      }
    } else if (Date.now() > replay.until) {
      setReplay(null);
      setToast({
        text: "Still no result. The page keeps refreshing and will show it when it lands.",
      });
    }
  }, [refresh, replay]);
  usePolling(tick, replay ? FAST_MS : SLOW_MS);

  const startReplay = async () => {
    setHint(null);
    if (MOCK) {
      setToast({
        text: "Demo data only: no agent is connected to this build.",
      });
      return;
    }
    try {
      await postReplay(id);
      setReplay({
        baseline: latestRunAt(entries),
        until: Date.now() + FAST_WINDOW_MS,
      });
      setToast({ text: "Agent is checking the corridor…", busy: true });
    } catch (e) {
      setToast({
        text: e instanceof Error ? e.message : "Could not start the replay.",
      });
    }
  };

  const feed = useMemo(() => buildFeed(entries), [entries]);
  const lastAt = useMemo(() => {
    const times = entries.map((e) => new Date(e.at).getTime());
    return times.length ? Math.max(...times) : 0;
  }, [entries]);
  const latestDraft = feed.find((i) => i.decision?.alert_text)?.draft;

  if (loading) return <DashboardSkeleton />;
  if (notFound) {
    return (
      <Problem
        title="Trip not found"
        body={`There is no trip called “${id}”. It may have been removed, or the link is incomplete.`}
        action={<LinkButton to="/new">Plan a trip</LinkButton>}
      />
    );
  }
  if (error && !data) {
    return (
      <Problem
        title="Can’t reach the agent"
        body={`We couldn’t load this trip (${error}). Check your connection and try again.`}
        action={
          <Button onClick={() => void refresh()}>
            <RefreshCw size={14} aria-hidden="true" />
            Try again
          </Button>
        }
      />
    );
  }
  if (!data) return null;

  const { trip, days, latest_decision: decision } = data;
  const used = usedSegmentIds(days);
  const latestRun = entries.find((e) => e.kind === "run");
  const pulse =
    landed || (latestRun?.kind === "run" && latestRun.trigger === "replay");

  return (
    <div className="mx-auto flex h-full max-w-[1280px] flex-col gap-3 px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <h1 className="font-display text-[30px] leading-[1.05] tracking-[-0.01em] lg:truncate lg:leading-none">
            {trip.label}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-2.5 text-[13px] text-muted">
            <span className="font-mono tabular text-snow/90">
              {fmtDay(trip.start_date)} → {fmtDay(trip.end_date)}
            </span>
            <Pill>
              <Car size={12} aria-hidden="true" />
              {trip.vehicle === "4x4" ? "4x4" : "2WD car"}
            </Pill>
            {MOCK && <Pill className="text-watch">Demo data</Pill>}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
          <LiveIndicator />
          <div className="flex flex-col items-start gap-1 sm:items-end">
            <Button onClick={() => void startReplay()} disabled={!!replay}>
              <RotateCcw
                size={14}
                className={replay ? "motion-safe:animate-spin" : ""}
                aria-hidden="true"
              />
              {replay ? "Agent is checking…" : "Replay Dec 5 closure"}
            </Button>
            <span className="text-[11.5px] text-muted">
              real event replay · Atal Tunnel closure
            </span>
          </div>
        </div>
      </div>

      <StatStrip decision={decision} lastAt={lastAt} used={used} />

      {(error || hint) && (
        <p
          role={error ? "alert" : "status"}
          className={`rounded-control border px-3 py-2 text-[13px] ${
            error
              ? "border-blocked/30 bg-blocked/10 text-[#fda4af]"
              : "border-watch/30 bg-watch/10 text-[#fcd34d]"
          }`}
        >
          {error ? `Could not refresh: ${error}` : hint}
        </p>
      )}

      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] gap-3 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section
          aria-label="Road ahead"
          className="flex min-h-0 flex-col gap-3"
        >
          <div className="h-[340px] min-h-0 lg:h-auto lg:flex-1">
            <TripMap decision={decision} pulse={pulse} used={used} />
          </div>
          <DayStrip days={days} decision={decision} />
        </section>

        <section aria-labelledby="activity-h" className="flex min-h-0 flex-col">
          <div className="mb-2 flex items-center justify-between">
            <h2
              id="activity-h"
              className="text-[12px] font-semibold uppercase tracking-[0.14em] text-muted"
            >
              {preview ? "Telegram preview" : "Agent activity"}
            </h2>
            <button
              type="button"
              aria-pressed={preview}
              onClick={() => setPreview((p) => !p)}
              className={`inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-[12px] font-medium ring-1 ring-inset transition-colors ${
                preview
                  ? "bg-glacier/10 text-glacier ring-glacier/40"
                  : "text-muted ring-line-strong hover:text-snow"
              }`}
            >
              <MessageCircle size={13} aria-hidden="true" />
              Telegram preview
            </button>
          </div>
          <div
            tabIndex={0}
            aria-labelledby="activity-h"
            className="min-h-0 flex-1 overflow-y-auto rounded-card overscroll-contain pr-1 [scrollbar-color:rgb(148_163_184/0.25)_transparent] [scrollbar-width:thin]"
          >
            {preview ? (
              <TelegramPreview
                trip={trip}
                decision={decision}
                draft={latestDraft}
              />
            ) : feed.length === 0 ? (
              <EmptyTimeline
                onReplay={() => void startReplay()}
                busy={!!replay}
              />
            ) : (
              <Timeline items={feed} />
            )}
          </div>
        </section>
      </div>

      <Toast message={toast?.text ?? null} busy={toast?.busy} />
    </div>
  );
}
