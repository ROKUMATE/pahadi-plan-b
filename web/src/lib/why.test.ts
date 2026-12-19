import { describe, expect, it } from "vitest";
import type { Decision } from "../types";
import { readableWhy, whyLine } from "./why";

const decision = (why: string[], bands: Decision["bands"]): Decision => ({
  trip_id: "t",
  at: "2026-12-19T10:00:00Z",
  segment_risks: {},
  bands,
  changed: true,
  alert_text: null,
  plan_b: null,
  why,
});

describe("readableWhy", () => {
  it("turns a scorer line into plain words", () => {
    expect(
      readableWhy(
        "restricted_4x4 (news, 0.5h old, conf 0.8) + 18cm snow next 12h, min -8°C, vis 150m",
      ),
    ).toBe("4x4 only · news, 30 min ago · 18 cm snow forecast");
  });

  it("handles weather-only and long-ago reasons", () => {
    expect(readableWhy("9cm snow next 12h, min -6°C")).toBe(
      "9 cm snow forecast · down to −6°C",
    );
    expect(readableWhy("closed (police, 3.2h old, conf 0.9)")).toBe(
      "Closed · police, 3 h ago",
    );
  });

  it("never shows internal codes", () => {
    expect(readableWhy("no specific reason")).toBe("");
  });
});

describe("whyLine", () => {
  const d = decision(["ATN-SIS: closed (police, 0.2h old, conf 0.9)"], {
    "ATN-SIS": "red",
    "DEL-CHD": "green",
  });

  it("finds the segment line", () => {
    expect(whyLine("ATN-SIS", d)).toBe("Closed · police, 12 min ago");
  });

  it("falls back for clear and unscored segments", () => {
    expect(whyLine("DEL-CHD", d)).toBe("No reports of trouble");
    expect(whyLine("SIS-KEY", d)).toBe("Not checked yet");
    expect(whyLine("ATN-SIS", null)).toBe("Not checked yet");
  });
});
