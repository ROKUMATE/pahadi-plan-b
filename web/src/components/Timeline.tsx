import { fmtTime, plural } from "../lib/format";
import { segmentName, SEGMENTS } from "../lib/corridor";
import type { FeedItem } from "../lib/feed";
import { runSteps } from "../lib/steps";
import type { Draft, DraftStatus, RunRecord } from "../types";
import ui from "../ui.module.css";
import styles from "./Timeline.module.css";

const TRIGGER: Record<RunRecord["trigger"], string> = {
  news: "Scheduled check",
  weather: "Weather check",
  replay: "Replay of the Dec 5 closure",
  manual: "Manual check",
};

const DRAFT_BADGE: Record<DraftStatus, { text: string; color: string }> = {
  PENDING: { text: "PENDING", color: "#6b4a00" },
  SENT: { text: "SENT", color: "#2e7d32" },
  IGNORED: { text: "IGNORED", color: "#5b6f84" },
};

/** "ATN-SIS: restricted_4x4 ..." -> "Atal Tunnel (N) → Sissu: restricted_4x4 ..." */
function readable(why: string): string {
  let text = why;
  for (const seg of SEGMENTS)
    text = text.split(`${seg.id}:`).join(`${segmentName(seg.id)}:`);
  return text;
}

function DraftLine({ draft }: { draft: Draft }) {
  const badge = DRAFT_BADGE[draft.status];
  return (
    <div className={styles.draft}>
      <span>Hotel request: “{draft.subject}”</span>
      <span className={ui.badge} style={{ color: badge.color }}>
        {badge.text}
      </span>
    </div>
  );
}

function Card({ item }: { item: FeedItem }) {
  const { run, decision, draft } = item;
  const alert = decision?.alert_text;
  const planB = decision?.plan_b;
  const skipped = run?.items_rejected ?? [];
  const why = decision?.why ?? [];
  return (
    <li className={styles.item}>
      <div className={styles.head}>
        <span className={styles.when}>{fmtTime(item.at)}</span>
        <span className={styles.kind}>
          {run
            ? TRIGGER[run.trigger]
            : decision
              ? "Earlier decision"
              : "Hotel request"}
        </span>
      </div>
      {run && (
        <ol className={styles.steps} aria-label="What the agent did">
          {runSteps(run, draft?.status).map((s, i) => (
            <li key={i}>{s}</li>
          ))}
        </ol>
      )}
      {alert && (
        <div className={styles.block}>
          <h4>Alert</h4>
          <p>{alert}</p>
        </div>
      )}
      {planB && (
        <div className={styles.block}>
          <h4>Plan B</h4>
          <p>{planB}</p>
        </div>
      )}
      {draft && <DraftLine draft={draft} />}
      {(why.length > 0 || skipped.length > 0 || run) && (
        <details className={styles.why}>
          <summary>Why?</summary>
          <ul>
            {why.map((w) => (
              <li key={w}>{readable(w)}</li>
            ))}
            {skipped.map((s) => (
              <li key={s.title}>
                Skipped “{s.title}”: {s.reason}
              </li>
            ))}
            {run && why.length === 0 && skipped.length === 0 && (
              <li>Nothing on the road changed enough to act on.</li>
            )}
            {run && (
              <li>
                {plural(run.signals_saved, "road signal")} saved, plan by{" "}
                {run.plan_source === "fallback"
                  ? "a safe template"
                  : run.plan_source
                    ? "the planning model"
                    : "no one (no alert needed)"}
                ; {run.tokens.input + run.tokens.output} tokens in{" "}
                {(run.duration_ms / 1000).toFixed(1)} s.
              </li>
            )}
          </ul>
        </details>
      )}
    </li>
  );
}

export default function Timeline({ items }: { items: FeedItem[] }) {
  if (items.length === 0) {
    return (
      <p className={styles.empty}>
        The agent has not checked this trip yet. Use “Replay Dec 5 closure” to
        watch it work.
      </p>
    );
  }
  return (
    <ol className={styles.list} aria-label="Agent activity, newest first">
      {items.map((item) => (
        <Card key={item.key} item={item} />
      ))}
    </ol>
  );
}
