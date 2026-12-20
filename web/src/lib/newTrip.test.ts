import { describe, expect, it } from "vitest";
import { toNewTrip } from "./newTrip";

describe("toNewTrip", () => {
  const parsed = [
    {
      date: "2027-01-01",
      segment_ids: ["DEL-CHD"],
      activity: "Back to Delhi",
      places: ["Delhi"],
      note: null,
    },
    {
      date: "2026-12-29",
      segment_ids: [],
      activity: " Shimla ",
      places: ["Shimla"],
      note: "Not on a monitored route",
    },
    {
      date: "2026-12-26",
      segment_ids: ["DEL-CHD", "CHD-MANDI"],
      activity: "Drive to Manali",
      places: ["Delhi", "Manali"],
      note: null,
    },
  ];

  it("sends only the API's fields, sorted, with empty optionals as null", () => {
    const body = toNewTrip({
      label: "  Himachal  ",
      vehicle: "4x4",
      days: parsed,
      chatId: "",
      hotel: "  ",
    });
    expect(body).toEqual({
      label: "Himachal",
      vehicle: "4x4",
      start_date: "2026-12-26",
      days: [
        {
          date: "2026-12-26",
          segment_ids: ["DEL-CHD", "CHD-MANDI"],
          activity: "Drive to Manali",
        },
        { date: "2026-12-29", segment_ids: [], activity: "Shimla" },
        {
          date: "2027-01-01",
          segment_ids: ["DEL-CHD"],
          activity: "Back to Delhi",
        },
      ],
      chat_id: null,
      hotel_email: null,
    });
    for (const d of body.days)
      expect(Object.keys(d).sort()).toEqual([
        "activity",
        "date",
        "segment_ids",
      ]);
  });

  it("keeps filled optionals and limits the label length", () => {
    const body = toNewTrip({
      label: "x".repeat(200),
      vehicle: "2wd",
      days: parsed,
      chatId: " 123 ",
      hotel: "a@example.com",
    });
    expect(body.label).toHaveLength(120);
    expect(body.chat_id).toBe("123");
    expect(body.hotel_email).toBe("a@example.com");
  });
});
