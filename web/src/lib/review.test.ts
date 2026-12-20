import { describe, expect, it } from "vitest";
import { SEGMENTS } from "./corridor";
import { placeRank } from "./coverage";
import { shortenLabel, visibleSegments } from "./review";

describe("visibleSegments (review chips)", () => {
  it("shows no chips for an unmonitored day until roads are added by hand", () => {
    expect(visibleSegments({ segment_ids: [] }, false)).toEqual([]);
    expect(visibleSegments({ segment_ids: [] }, true)).toHaveLength(
      SEGMENTS.length,
    );
  });

  it("shows only the selected chips of a monitored day, in the day's order", () => {
    const shown = visibleSegments(
      { segment_ids: ["KUL-MNL", "MANDI-KUL"] },
      false,
    );
    expect(shown.map((s) => s.id)).toEqual(["KUL-MNL", "MANDI-KUL"]);
  });

  it("shows every corridor chip once the day's roads are opened", () => {
    expect(
      visibleSegments({ segment_ids: ["DEL-CHD"] }, true).map((s) => s.id),
    ).toEqual(SEGMENTS.map((s) => s.id));
  });
});

describe("placeRank", () => {
  it("orders places along the corridor and ignores case", () => {
    expect(placeRank("delhi")).toBe(0);
    expect(placeRank("Manali")).toBeGreaterThan(placeRank("Chandigarh"));
    expect(placeRank("Keylong")).toBeGreaterThan(placeRank("Sissu"));
    expect(placeRank("Shimla")).toBe(-1);
  });
});

describe("shortenLabel", () => {
  const days = [
    { date: "2027-01-01", places: ["Delhi"] },
    { date: "2026-12-26", places: ["Delhi", "Manali"] },
    { date: "2026-12-28", places: ["Sissu"] },
    { date: "2026-12-29", places: ["Shimla"] },
  ];

  it("keeps a short label as it is", () => {
    expect(shortenLabel("  Family trip  ", days)).toBe("Family trip");
  });

  it("turns a long label into first place → furthest corridor place, dates", () => {
    const long =
      "Delhi to Manali then a long Himachal circuit via Shimla, Kasol and Bir";
    expect(shortenLabel(long, days)).toBe("Delhi → Sissu, 26 Dec – 1 Jan");
  });

  it("names a single place once", () => {
    const one = [{ date: "2026-12-26", places: ["Manali"] }];
    expect(shortenLabel("x".repeat(60), one)).toBe("Manali, 26 Dec");
  });

  it("cuts at a word boundary when there are no places to go on", () => {
    const long = "A very long itinerary name that keeps going past the limit";
    const out = shortenLabel(long, [{ date: "2026-12-26" }]);
    expect(out.endsWith("…")).toBe(true);
    expect(out.length).toBeLessThanOrEqual(41);
    expect(out).not.toMatch(/\s…$/);
    expect(long.startsWith(out.slice(0, -1))).toBe(true);
  });
});
