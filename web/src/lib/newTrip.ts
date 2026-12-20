import type { NewTrip, ParsedDay, Vehicle } from "../types";

const LABEL_MAX = 120;
const ACTIVITY_MAX = 300;

/** The wizard's state as the exact body of POST /trips: only the fields the API takes
 *  (parser-only `places`, `note` and `coverage` are dropped), days sorted by date,
 *  and empty optional fields sent as null. */
export function toNewTrip(input: {
  label: string;
  vehicle: Vehicle;
  days: ParsedDay[];
  chatId: string;
  hotel: string;
}): NewTrip {
  const days = [...input.days]
    .sort((a, b) => a.date.localeCompare(b.date))
    .map((d) => ({
      date: d.date,
      segment_ids: d.segment_ids,
      activity: d.activity.trim().slice(0, ACTIVITY_MAX),
    }));
  return {
    label: input.label.trim().slice(0, LABEL_MAX) || "My winter trip",
    vehicle: input.vehicle,
    start_date: days[0].date,
    days,
    chat_id: input.chatId.trim() || null,
    hotel_email: input.hotel.trim() || null,
  };
}
