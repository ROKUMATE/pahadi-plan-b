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

describe("Setup: paste step guidance", () => {
  it("lists the recognised places from the exported data, with the outside note", () => {
    open();
    const panel = screen.getByTestId("coverage-panel");
    for (const place of ["Delhi", "Ambala", "Mandi", "Naggar", "Keylong"])
      expect(panel).toHaveTextContent(place);
    expect(panel).toHaveTextContent("Delhi → Manali → Atal Tunnel → Lahaul");
    expect(panel).toHaveTextContent(
      "Places outside this list are kept in your plan but not watched.",
    );
  });

  it("fills the box from either example", () => {
    open();
    const box = screen.getByLabelText(/your plan/i) as HTMLTextAreaElement;
    fireEvent.click(
      screen.getByRole("button", {
        name: /use this example: partly off the corridor/i,
      }),
    );
    expect(box.value).toMatch(/28–29 Dec stay in Manali/);
    expect(box.value.split("\n")).toHaveLength(5); // one line per day
    fireEvent.click(
      screen.getByRole("button", { name: /use this example: the demo trip/i }),
    );
    expect(box.value).toMatch(/Dec 26 drive Delhi to Manali/);
  });

  it("shows the covered places on the not-covered card", async () => {
    await readItinerary(new NotCoveredError("nope", ["Gwalior"]));
    const card = await screen.findByTestId("not-covered");
    expect(card).toHaveTextContent("Places we do watch");
    expect(card).toHaveTextContent("Chandigarh");
  });
});

describe("Setup: review step roads and banner", () => {
  const mixed: ParsedItinerary = {
    label: "Himachal",
    vehicle: "4x4",
    coverage: "partial",
    days: [
      day("2026-12-26", ["KUL-MNL"]),
      day("2026-12-29", [], { note: "Not on a monitored route" }),
    ],
  };
  const chips = () =>
    screen
      .getAllByRole("button")
      .filter(
        (b) => b.hasAttribute("aria-pressed") && /→/.test(b.textContent!),
      );

  it("hides roads on an unmonitored day until they are added by hand", async () => {
    await readItinerary(mixed);
    await screen.findByText("Not on a monitored route");
    expect(chips().map((c) => c.textContent)).toEqual(["Kullu → Manali"]);
    fireEvent.click(screen.getByRole("button", { name: "Add roads manually" }));
    expect(chips().length).toBe(1 + 8); // the monitored day's chip plus all eight
  });

  it("shows only selected roads on a monitored day, all on Edit roads", async () => {
    await readItinerary(mixed);
    fireEvent.click(await screen.findByRole("button", { name: "Edit roads" }));
    expect(chips().length).toBe(8);
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(chips().length).toBe(1);
  });

  it("opens the covered-places sheet from the banner and closes it", async () => {
    await readItinerary(mixed);
    fireEvent.click(
      await screen.findByRole("button", { name: "See covered places" }),
    );
    const dialog = screen.getByRole("dialog", {
      name: /where pahadi plan b watches/i,
    });
    expect(dialog).toHaveTextContent("Bhuntar");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("shortens a long parsed label", async () => {
    await readItinerary({
      ...mixed,
      label:
        "Delhi to Manali then a long Himachal circuit via Shimla, Kasol and Bir",
      days: [
        day("2026-12-26", ["KUL-MNL"], { places: ["Delhi", "Manali"] }),
        day("2026-12-29", [], { places: ["Shimla"] }),
      ],
    });
    expect(await screen.findByLabelText("Trip name")).toHaveValue(
      "Delhi → Manali, 26 Dec – 29 Dec",
    );
  });
});
