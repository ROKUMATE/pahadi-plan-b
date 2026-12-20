import type {
  EmailStatus,
  NewTrip,
  ParsedItinerary,
  TimelineResponse,
  Trip,
  TripDay,
  TripResponse,
} from "./types";

const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/+$/, "");

/** With no VITE_API_URL the app reads public/mock/*.json, so it runs with no backend. */
export const MOCK = BASE === "";

export class ApiError extends Error {
  status: number;
  details: unknown;
  constructor(status: number, message: string, details?: unknown) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

/** The 422 for an itinerary with no day on the monitored corridor. */
export class NotCoveredError extends ApiError {
  places: string[];
  constructor(message: string, places: string[]) {
    super(422, message, { coverage: "none", places });
    this.places = places;
  }
}

function parseJson(text: string): unknown {
  try {
    return text ? JSON.parse(text) : null;
  } catch {
    return null;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError(
      0,
      "Could not reach the server. Check your connection and try again.",
    );
  }
  const text = await response.text();
  const body = parseJson(text);
  if (!response.ok) {
    const parsed = body as { error?: string; details?: unknown } | null;
    const message = parsed?.error ?? `The server answered ${response.status}.`;
    throw new ApiError(response.status, message, parsed?.details);
  }
  return body as T;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});

const mock = <T>(name: string) =>
  request<T>(`${import.meta.env.BASE_URL}mock/${name}.json`);
const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export function getTrip(tripId: string): Promise<TripResponse> {
  return MOCK
    ? mock("trip")
    : request(`${BASE}/trips/${encodeURIComponent(tripId)}`);
}

export function getTimeline(tripId: string): Promise<TimelineResponse> {
  return MOCK
    ? mock("timeline")
    : request(`${BASE}/trips/${encodeURIComponent(tripId)}/timeline`);
}

export async function postReplay(tripId: string): Promise<void> {
  if (MOCK) {
    await pause(400);
    return;
  }
  await request(`${BASE}/replay`, json({ trip_id: tripId }));
}

export async function parseItinerary(text: string): Promise<ParsedItinerary> {
  if (MOCK) {
    await pause(600);
    if (/gwalior|dehradun|mussoorie/i.test(text))
      throw new NotCoveredError(
        "Pahadi Plan B currently watches the Delhi–Manali–Atal Tunnel–Lahaul corridor. Your route (Gwalior, Dehradun, Mussoorie) isn't covered yet.",
        ["Gwalior", "Dehradun", "Mussoorie"],
      );
    return mock("parse");
  }
  try {
    return await request(`${BASE}/trips/parse`, json({ text }));
  } catch (e) {
    const d =
      e instanceof ApiError
        ? (e.details as { coverage?: string; places?: string[] } | undefined)
        : undefined;
    if (e instanceof ApiError && e.status === 422 && d?.coverage === "none")
      throw new NotCoveredError(e.message, d.places ?? []);
    throw e;
  }
}

/** Is the address a verified SES identity? Read-only: it never sends or verifies anything. */
export async function getEmailStatus(address: string): Promise<EmailStatus> {
  if (MOCK) {
    await pause(250);
    return address.includes("unverified") ? "unverified" : "verified";
  }
  const r = await request<{ status: EmailStatus }>(
    `${BASE}/email-status?address=${encodeURIComponent(address)}`,
  );
  return r.status;
}

export async function createTrip(trip: NewTrip): Promise<{
  trip: Trip;
  days: TripDay[];
  hotel_email_status?: EmailStatus | null;
}> {
  if (MOCK) {
    const { trip: demo, days } = await mock<TripResponse>("trip");
    return {
      trip: { ...demo, label: trip.label, vehicle: trip.vehicle },
      days,
    };
  }
  return request(`${BASE}/trips`, json(trip));
}
