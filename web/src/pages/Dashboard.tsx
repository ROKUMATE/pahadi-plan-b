import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, MOCK, getTimeline, getTrip, postReplay } from "../api";
import DayStrip from "../components/DayStrip";
import Timeline from "../components/Timeline";
import TripMap from "../components/TripMap";
import { fmtDay } from "../lib/format";
import { buildFeed, latestRunAt } from "../lib/feed";
import { usePolling } from "../lib/usePolling";
import type { Entry, TripResponse } from "../types";
import ui from "../ui.module.css";
import styles from "./Dashboard.module.css";

const FAST_MS = 5_000;
const SLOW_MS = 60_000;
const FAST_WINDOW_MS = 120_000;

interface Replay {
  baseline: number;
  until: number;
}

export default function Dashboard() {
  const { id = "" } = useParams();
  const [data, setData] = useState<TripResponse | null>(null);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [loading, setLoading] = useState(true);
  const [replay, setReplay] = useState<Replay | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [hint, setHint] = useState<string | null>(null);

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
    if (!toast) return;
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
      setToast("The agent finished checking.");
      if (run && run.kind === "run" && !run.alerted && !run.changed) {
        setHint(
          "Already alerted for this state — reset the demo to replay again.",
        );
      }
    } else if (Date.now() > replay.until) {
      setReplay(null);
      setToast(
        "Still no result. The page keeps refreshing and will show it when it lands.",
      );
    }
  }, [refresh, replay]);
  usePolling(tick, replay ? FAST_MS : SLOW_MS);

  const startReplay = async () => {
    setHint(null);
    if (MOCK) {
      setToast("Demo data only: no agent is connected to this build.");
      return;
    }
    try {
      await postReplay(id);
      setReplay({
        baseline: latestRunAt(entries),
        until: Date.now() + FAST_WINDOW_MS,
      });
      setToast("Agent is checking…");
    } catch (e) {
      setToast(e instanceof Error ? e.message : "Could not start the replay.");
    }
  };

  if (loading) return <p className={styles.loading}>Loading trip…</p>;
  if (notFound) {
    return (
      <div className={styles.empty}>
        <h1>Trip not found</h1>
        <p>There is no trip called “{id}”.</p>
        <Link to="/" className={ui.button}>
          Back to start
        </Link>
      </div>
    );
  }
  if (error && !data) {
    return (
      <div className={styles.empty}>
        <p className={ui.error} role="alert">
          {error}
        </p>
        <button className={ui.button} onClick={() => void refresh()}>
          Try again
        </button>
      </div>
    );
  }
  if (!data) return null;

  const { trip, days, latest_decision: decision } = data;
  const feed = buildFeed(entries);
  return (
    <>
      <div className={styles.top}>
        <div>
          <h1>{trip.label}</h1>
          <p className={styles.meta}>
            {fmtDay(trip.start_date)} to {fmtDay(trip.end_date)} ·{" "}
            {trip.vehicle === "4x4" ? "4x4 vehicle" : "Two-wheel-drive car"}
            {MOCK && " · demo data"}
          </p>
        </div>
        <div className={styles.actions}>
          <button
            className={ui.button}
            onClick={() => void startReplay()}
            disabled={!!replay}
          >
            {replay ? "Agent is checking…" : "Replay Dec 5 closure"}
          </button>
          <span className={ui.hint}>
            A replay of a real event: the Atal Tunnel closure.
          </span>
        </div>
      </div>

      {error && (
        <p className={ui.error} role="alert">
          Could not refresh: {error}
        </p>
      )}
      {hint && (
        <p className={ui.notice} role="status">
          {hint}
        </p>
      )}

      <div className={styles.grid}>
        <div className={styles.col}>
          <section aria-labelledby="map-h">
            <h2 id="map-h">Road ahead</h2>
            <TripMap decision={decision} />
          </section>
          <section aria-labelledby="days-h">
            <h2 id="days-h">Your days</h2>
            <DayStrip days={days} decision={decision} />
          </section>
        </div>
        <section aria-labelledby="activity-h" className={styles.col}>
          <h2 id="activity-h">Agent activity</h2>
          <Timeline items={feed} />
        </section>
      </div>

      <div
        className={styles.toast}
        role="status"
        aria-live="polite"
        hidden={!toast}
      >
        {toast}
      </div>
    </>
  );
}
