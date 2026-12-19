import { describe, expect, it } from "vitest";
import timeline from "../../public/mock/timeline.json";
import type { Entry, RunRecord } from "../types";
import { buildFeed, latestRunAt } from "./feed";
import { runStepItems, runSteps, stepsText } from "./steps";
import { toggleSegment } from "./corridor";

const entries = timeline.entries as Entry[];
const runs = entries.filter(
  (e): e is Extract<Entry, { kind: "run" }> => e.kind === "run",
);

describe("runSteps", () => {
  it("describes an alerting replay run in plain words", () => {
    const text = stepsText(runs[0] as RunRecord, "PENDING");
    expect(text).toBe(
      "Replayed 4 saved reports → 3 were road reports, 1 skipped → opened 1 article in a cloud browser → risk changed on 2 segments → alert sent on Telegram → hotel request waiting for approval",
    );
  });

  it("describes a quiet run", () => {
    expect(runSteps(runs[1] as RunRecord)).toEqual([
      "Checked 2 items → 0 were road reports, 2 skipped",
      "no change in risk since the last check",
    ]);
  });

  it("reports what happened to the hotel request", () => {
    expect(runSteps(runs[0] as RunRecord, "SENT").at(-1)).toBe(
      "hotel request sent after approval",
    );
    expect(runSteps(runs[0] as RunRecord, "IGNORED").at(-1)).toBe(
      "hotel request ignored",
    );
  });

  it("handles a weather wake-up with no items", () => {
    const run = {
      ...runs[1],
      trigger: "weather",
      items_in: 0,
      items_rejected: [],
    } as RunRecord;
    expect(runSteps(run)[0]).toBe("Woke up for a heavy-snow forecast");
  });
});

describe("buildFeed", () => {
  it("pairs a run with its decision and draft, newest first", () => {
    const feed = buildFeed(entries);
    expect(feed).toHaveLength(2);
    expect(feed[0].run?.alerted).toBe(true);
    expect(feed[0].decision?.plan_b).toContain("Swap days");
    expect(feed[0].draft?.status).toBe("PENDING");
    expect(feed[1].draft).toBeUndefined();
  });

  it("keeps decisions and drafts that have no run", () => {
    const feed = buildFeed(entries.filter((e) => e.kind !== "run"));
    expect(feed.map((f) => [f.run, !!f.decision, !!f.draft])).toEqual([
      [undefined, true, false],
      [undefined, false, true],
      [undefined, true, false],
    ]);
  });

  it("finds the newest run time", () => {
    expect(latestRunAt(entries)).toBe(new Date(runs[0].at).getTime());
    expect(latestRunAt([])).toBe(0);
  });
});

describe("toggleSegment", () => {
  it("adds in corridor order and keeps a return trip reversed", () => {
    expect(toggleSegment(["MNL-SOL"], "SOL-ATS")).toEqual([
      "MNL-SOL",
      "SOL-ATS",
    ]);
    expect(toggleSegment(["SOL-ATS", "MNL-SOL"], "KUL-MNL")).toEqual([
      "SOL-ATS",
      "MNL-SOL",
      "KUL-MNL",
    ]);
  });

  it("removes a segment", () => {
    expect(toggleSegment(["MNL-SOL", "SOL-ATS"], "MNL-SOL")).toEqual([
      "SOL-ATS",
    ]);
  });
});

describe("runStepItems", () => {
  it("splits a run into one action per row", () => {
    const items = runStepItems(runs[0], "PENDING");
    expect(items[0].kind).toBe("search");
    expect(items.map((i) => i.kind)).toContain("score");
    expect(items.at(-1)).toEqual({
      kind: "mail",
      text: "Hotel request drafted, waiting for your approval",
    });
  });
});
