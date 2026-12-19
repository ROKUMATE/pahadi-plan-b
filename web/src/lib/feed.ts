import type { Decision, Draft, Entry, RunRecord } from "../types";

/** One card on the timeline: a run with the decision and draft it produced. Decisions and
 * drafts stored before run records existed show up as cards without a run. */
export interface FeedItem {
  key: string;
  at: string;
  run?: RunRecord;
  decision?: Decision;
  draft?: Draft;
}

const time = (iso: string) => new Date(iso).getTime();

export function buildFeed(entries: Entry[]): FeedItem[] {
  const runs = entries.filter(
    (e): e is Extract<Entry, { kind: "run" }> => e.kind === "run",
  );
  const decisions = entries.filter(
    (e): e is Extract<Entry, { kind: "decision" }> => e.kind === "decision",
  );
  const drafts = entries.filter(
    (e): e is Extract<Entry, { kind: "draft" }> => e.kind === "draft",
  );
  const usedDecisions = new Set<string>();
  const usedDrafts = new Set<string>();

  const items: FeedItem[] = runs.map((run) => {
    const decision = decisions.find((d) => time(d.at) === time(run.at));
    if (decision) usedDecisions.add(decision.at);
    const draft = run.draft_id
      ? drafts.find((d) => d.draft_id === run.draft_id)
      : undefined;
    if (draft) usedDrafts.add(draft.draft_id);
    return { key: `run-${run.at}`, at: run.at, run, decision, draft };
  });
  for (const decision of decisions) {
    if (!usedDecisions.has(decision.at)) {
      items.push({ key: `decision-${decision.at}`, at: decision.at, decision });
    }
  }
  for (const draft of drafts) {
    if (!usedDrafts.has(draft.draft_id)) {
      items.push({
        key: `draft-${draft.draft_id}`,
        at: draft.created_at,
        draft,
      });
    }
  }
  return items.sort((a, b) => time(b.at) - time(a.at));
}

export function latestRunAt(entries: Entry[]): number {
  return entries.reduce(
    (max, e) => (e.kind === "run" ? Math.max(max, time(e.at)) : max),
    0,
  );
}
