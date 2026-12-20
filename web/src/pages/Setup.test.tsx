import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NotCoveredError } from "../api";
import type { ParsedItinerary } from "../types";
import Setup, { SES_DEMO_NOTE, checkDays } from "./Setup";

const api = vi.hoisted(() => ({
  parseItinerary: vi.fn(),
  getEmailStatus: vi.fn(),
  createTrip: vi.fn(),
}));
vi.mock("../api", async (orig) => ({
  ...(await orig<typeof import("../api")>()),
  ...api,
}));

const day = (date: string, segment_ids: string[], extra = {}) => ({
  date,
  segment_ids,
  activity: "Drive",
  ...extra,
});

function open() {
  return render(
    <MemoryRouter initialEntries={["/new"]}>
      <Routes>
        <Route path="/new" element={<Setup />} />
        <Route path="/trip/:id" element={<p>dashboard</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

async function readItinerary(result: ParsedItinerary | Error) {
  if (result instanceof Error) api.parseItinerary.mockRejectedValue(result);
  else api.parseItinerary.mockResolvedValue(result);
  open();
  fireEvent.change(screen.getByLabelText(/your plan/i), {
    target: { value: "some plan" },
  });
  fireEvent.click(screen.getByRole("button", { name: /read itinerary/i }));
}

beforeEach(() => {
  api.getEmailStatus.mockResolvedValue("verified");
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("checkDays", () => {
  it("allows unmonitored days but needs one monitored day", () => {
    const ok = [day("2026-12-26", ["DEL-CHD"]), day("2026-12-27", [])];
    expect(checkDays(ok)).toBeNull();
    expect(checkDays([day("2026-12-26", [])])).toMatch(/at least one road/);
  });
});

describe("Setup: route not covered", () => {
  it("shows the designed state with the places and a demo button", async () => {
    await readItinerary(
      new NotCoveredError(
        "Pahadi Plan B currently watches the Delhi–Manali–Atal Tunnel–Lahaul corridor. Your route (Gwalior, Dehradun) isn't covered yet.",
        ["Gwalior", "Dehradun"],
      ),
    );
    const card = await screen.findByTestId("not-covered");
    expect(card).toHaveTextContent("isn't covered yet");
    expect(card).toHaveTextContent("Gwalior");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument(); // not a generic error
    fireEvent.click(screen.getByRole("button", { name: /try the demo trip/i }));
    expect(await screen.findByText("dashboard")).toBeInTheDocument();
  });
});

describe("Setup: partly covered", () => {
  it("greys unmonitored days and says why", async () => {
    await readItinerary({
      label: "Mixed",
      vehicle: null,
      coverage: "partial",
      days: [
        day("2026-12-26", ["CHD-MANDI"]),
        day("2026-12-28", [], { note: "Not on a monitored route" }),
      ],
    });
    expect(
      await screen.findByText(/1 day of 2 are on the monitored/i),
    ).toBeInTheDocument();
    const cards = document.querySelectorAll("[data-unmonitored]");
    expect([...cards].map((c) => c.getAttribute("data-unmonitored"))).toEqual([
      "false",
      "true",
    ]);
    expect(screen.getByText("Not on a monitored route")).toBeInTheDocument();
  });
});

describe("Setup: hotel email in SES sandbox", () => {
  const full: ParsedItinerary = {
    label: "T",
    vehicle: "4x4",
    coverage: "full",
    days: [day("2026-12-26", ["CHD-MANDI"])],
  };

  it("warns, after a pause, only for an unverified address", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      api.getEmailStatus.mockResolvedValue("unverified");
      await readItinerary(full);
      const input = await screen.findByLabelText("Hotel email");
      fireEvent.change(input, { target: { value: "who@example.com" } });
      expect(api.getEmailStatus).not.toHaveBeenCalled(); // debounced
      await act(async () => {
        await vi.advanceTimersByTimeAsync(700);
      });
      await waitFor(() =>
        expect(screen.getByTestId("ses-demo-note")).toHaveTextContent(
          SES_DEMO_NOTE,
        ),
      );
      expect(api.getEmailStatus).toHaveBeenCalledWith("who@example.com");

      api.getEmailStatus.mockResolvedValue("verified");
      fireEvent.change(input, { target: { value: "ok@example.com" } });
      await act(async () => {
        await vi.advanceTimersByTimeAsync(700);
      });
      await waitFor(() =>
        expect(screen.queryByTestId("ses-demo-note")).not.toBeInTheDocument(),
      );
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("Setup: start watching", () => {
  const partial: ParsedItinerary = {
    label: "Himachal",
    vehicle: "4x4",
    coverage: "partial",
    places: ["Delhi", "Shimla"],
    days: [
      day("2026-12-26", ["DEL-CHD"], { places: ["Delhi"], note: null }),
      day("2026-12-29", [], {
        places: ["Shimla"],
        note: "Not on a monitored route",
      }),
      day("2027-01-01", ["DEL-CHD"], { places: ["Delhi"], note: null }),
    ],
  };

  async function toLastStep() {
    await readItinerary(partial);
    fireEvent.click(await screen.findByRole("button", { name: /continue/i }));
    return screen.findByRole("button", { name: /start watching/i });
  }

  it("posts only the API's fields, with empty optionals as null", async () => {
    api.createTrip.mockResolvedValue({ trip: { trip_id: "t-1" }, days: [] });
    fireEvent.click(await toLastStep());
    await waitFor(() => expect(api.createTrip).toHaveBeenCalledTimes(1));
    const body = api.createTrip.mock.calls[0][0];
    expect(body).toMatchObject({
      label: "Himachal",
      vehicle: "4x4",
      start_date: "2026-12-26",
      chat_id: null,
      hotel_email: null,
    });
    expect(body.days).toHaveLength(3);
    for (const d of body.days)
      expect(Object.keys(d).sort()).toEqual([
        "activity",
        "date",
        "segment_ids",
      ]);
  });

  it("shows the server's field-level reason, not a generic line", async () => {
    api.createTrip.mockRejectedValue(
      new Error("invalid request body: days.1.segment_ids.0: bad id"),
    );
    fireEvent.click(await toLastStep());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "days.1.segment_ids.0: bad id",
    );
  });
});
