import { describe, expect, it } from "vitest";
import { countdown, nextTick, since } from "./tick";

const t = (iso: string) => Date.parse(iso);

describe("nextTick", () => {
  it("steps from the anchor in 30-minute periods", () => {
    const anchor = t("2026-12-19T12:50:44Z");
    expect(nextTick(t("2026-12-19T18:30:00Z"), anchor)).toBe(
      t("2026-12-19T18:50:44Z"),
    );
    expect(nextTick(t("2026-12-19T18:50:44Z"), anchor)).toBe(
      t("2026-12-19T19:20:44Z"),
    );
  });

  it("uses :00 / :30 without an anchor", () => {
    expect(nextTick(t("2026-12-19T18:12:00Z"), null)).toBe(
      t("2026-12-19T18:30:00Z"),
    );
  });
});

describe("countdown and since", () => {
  it("formats mm:ss and never goes negative", () => {
    expect(countdown(0, 761_000)).toBe("12:41");
    expect(countdown(5_000, 0)).toBe("00:00");
  });

  it("says how long ago", () => {
    expect(since(t("2026-12-19T10:04:30Z"), t("2026-12-19T10:00:00Z"))).toBe(
      "4 min ago",
    );
    expect(since(t("2026-12-19T10:00:20Z"), t("2026-12-19T10:00:00Z"))).toBe(
      "just now",
    );
    expect(since(t("2026-12-19T13:00:00Z"), t("2026-12-19T10:00:00Z"))).toBe(
      "3 h ago",
    );
  });
});
