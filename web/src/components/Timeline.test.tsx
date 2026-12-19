import { render, screen, within } from "@testing-library/react";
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
      within(list).getByText("alert sent on Telegram"),
    ).toBeInTheDocument();
    expect(
      within(list).getByText("hotel request waiting for approval"),
    ).toBeInTheDocument();
    expect(within(list).getByText("PENDING")).toBeInTheDocument();
    expect(
      within(list).getByText(/Swap days: do Solang Nala/),
    ).toBeInTheDocument();
    expect(within(list).getAllByText("Why?")).toHaveLength(2);
  });

  it("has an empty state", () => {
    render(<Timeline items={[]} />);
    expect(
      screen.getByText(/has not checked this trip yet/i),
    ).toBeInTheDocument();
  });
});
