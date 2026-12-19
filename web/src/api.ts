import type {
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
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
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
    const message =
      (body as { error?: string } | null)?.error ??
      `The server answered ${response.status}.`;
    throw new ApiError(response.status, message);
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
    return mock("parse");
  }
  return request(`${BASE}/trips/parse`, json({ text }));
}

export async function createTrip(
  trip: NewTrip,
): Promise<{ trip: Trip; days: TripDay[] }> {
  if (MOCK) {
    const { trip: demo, days } = await mock<TripResponse>("trip");
    return {
      trip: { ...demo, label: trip.label, vehicle: trip.vehicle },
      days,
    };
  }
  return request(`${BASE}/trips`, json(trip));
}
