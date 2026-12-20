import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import timeline from "../../public/mock/timeline.json";
import { buildFeed } from "../lib/feed";
import type { Entry } from "../types";
import Timeline from "./Timeline";

describe("Timeline", () => {
  it("shows the run steps, alert, Plan B and the draft status", () => {
    render(<Timeline items={buildFeed(timeline.entries as Entry[])} />);
    const list = screen.getByRole("list", { name: /agent activity/i });
    expect(
      within(list).getByText("Alert sent on Telegram"),
    ).toBeInTheDocument();
    expect(
      within(list).getByText(
        "Hotel request drafted, waiting for your approval",
      ),
    ).toBeInTheDocument();
    expect(
      within(list).getByText("Waiting for your approval"),
    ).toBeInTheDocument();
    expect(
      within(list).getByText(/Swap days: do Solang Nala/),
    ).toBeInTheDocument();
    expect(within(list).getAllByRole("button", { name: "Why" })).toHaveLength(
      2,
    );
  });

  it("explains a run in plain words when Why is opened", () => {
    render(<Timeline items={buildFeed(timeline.entries as Entry[])} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Why" })[0]);
    expect(
      screen.getByText("4x4 only · news, 30 min ago · 18 cm snow forecast"),
    ).toBeInTheDocument();
    // the guardrail's rejection shows in the run's why
    expect(
      screen.getByText("Model plan rejected: named Sissu, which is blocked."),
    ).toBeInTheDocument();
  });

  it("shows a failed hotel request with its reason", () => {
    const entries = (timeline.entries as Entry[]).map((e) =>
      e.kind === "draft"
        ? {
            ...e,
            status: "FAILED" as const,
            status_reason: "this address isn't verified in demo mode",
          }
        : e,
    );
    render(<Timeline items={buildFeed(entries)} />);
    expect(screen.getAllByText("Failed").length).toBeGreaterThan(0);
    expect(
      screen.getByText(/Couldn’t send: this address isn't verified/),
    ).toBeInTheDocument();
  });
});
