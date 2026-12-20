import type { DraftStatus, RunRecord } from "../types";
import { plural } from "./format";

const DRAFT_STEP: Record<DraftStatus, string> = {
  PENDING: "hotel request waiting for approval",
  SENT: "hotel request sent after approval",
  IGNORED: "hotel request ignored",
  FAILED: "hotel request could not be sent",
};

/** What one agent run did, in plain words, as the steps shown on the timeline. */
export function runSteps(run: RunRecord, draftStatus?: DraftStatus): string[] {
  const steps: string[] = [];
  const skipped = run.items_rejected.length;
  if (run.trigger === "weather" && run.items_in === 0) {
    steps.push("Woke up for a heavy-snow forecast");
  } else {
    const verb = run.trigger === "replay" ? "Replayed" : "Checked";
    const what = run.trigger === "replay" ? "saved reports" : "items";
    let text = `${verb} ${run.items_in} ${what}`;
    if (run.items_in > 0) {
      text += ` → ${run.items_kept} ${run.items_kept === 1 ? "was a road report" : "were road reports"}`;
      if (skipped > 0) text += `, ${skipped} skipped`;
    }
    steps.push(text);
  }
  if (run.articles_opened > 0) {
    steps.push(
      `opened ${plural(run.articles_opened, "article")} in a cloud browser`,
    );
  }
  const worry = Object.values(run.bands).filter((b) => b !== "green").length;
  if (run.changed) {
    steps.push(
      worry > 0
        ? `risk changed on ${plural(worry, "segment")}`
        : "risk eased: every segment is clear again",
    );
  } else {
    steps.push("no change in risk since the last check");
  }
  if (run.alerted) steps.push("alert sent on Telegram");
  else if (run.changed && worry > 0) steps.push("alert could not be sent");
  if (run.draft_id) steps.push(DRAFT_STEP[draftStatus ?? "PENDING"]);
  return steps;
}

export function stepsText(run: RunRecord, draftStatus?: DraftStatus): string {
  return runSteps(run, draftStatus).join(" → ");
}

export type StepKind = "search" | "read" | "browse" | "score" | "send" | "mail";

export interface StepItem {
  kind: StepKind;
  text: string;
  /** A step that did not go to plan (alert not sent). */
  warn?: boolean;
}

const DRAFT_ITEM: Record<DraftStatus, string> = {
  PENDING: "Hotel request drafted, waiting for your approval",
  SENT: "Hotel request sent after your approval",
  IGNORED: "Hotel request ignored",
  FAILED: "Hotel request could not be sent (address not verified in demo mode)",
};

/** The same run as ``runSteps``, split one action per row for the timeline's stepper. */
export function runStepItems(
  run: RunRecord,
  draftStatus?: DraftStatus,
): StepItem[] {
  const items: StepItem[] = [];
  const skipped = run.items_rejected.length;
  if (run.trigger === "weather" && run.items_in === 0) {
    items.push({ kind: "search", text: "Woke up for a heavy-snow forecast" });
  } else {
    const what =
      run.trigger === "replay" ? "saved reports from Dec 5" : "new items";
    items.push({
      kind: "search",
      text: `${run.trigger === "replay" ? "Replayed" : "Checked"} ${run.items_in} ${what}`,
    });
    if (run.items_in > 0) {
      let text = `${run.items_kept} ${run.items_kept === 1 ? "was a road report" : "were road reports"}`;
      if (skipped > 0) text += `, ${skipped} skipped`;
      items.push({ kind: "read", text });
    }
  }
  if (run.articles_opened > 0) {
    items.push({
      kind: "browse",
      text: `Opened ${plural(run.articles_opened, "article")} in a cloud browser`,
    });
  }
  const worry = Object.values(run.bands).filter((b) => b !== "green").length;
  items.push({
    kind: "score",
    text: run.changed
      ? worry > 0
        ? `Risk changed on ${plural(worry, "segment")}`
        : "Risk eased: every segment is clear again"
      : "No change in risk since the last check",
  });
  if (run.alerted) items.push({ kind: "send", text: "Alert sent on Telegram" });
  else if (run.changed && worry > 0)
    items.push({ kind: "send", text: "Alert could not be sent", warn: true });
  if (run.draft_id)
    items.push({ kind: "mail", text: DRAFT_ITEM[draftStatus ?? "PENDING"] });
  return items;
}
