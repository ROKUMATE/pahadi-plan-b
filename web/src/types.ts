export type Band = "green" | "amber" | "red";
export type Vehicle = "2wd" | "4x4";
export type DraftStatus = "PENDING" | "SENT" | "IGNORED";

export interface Trip {
  trip_id: string;
  chat_id: string | null;
  vehicle: Vehicle;
  start_date: string;
  end_date: string;
  label: string;
  hotel_email: string | null;
}

export interface TripDay {
  trip_id: string;
  date: string;
  segment_ids: string[];
  activity: string;
}

export interface Decision {
  trip_id: string;
  at: string;
  segment_risks: Record<string, number>;
  bands: Record<string, Band>;
  changed: boolean;
  alert_text: string | null;
  plan_b: string | null;
  why: string[];
}

export interface Draft {
  draft_id: string;
  trip_id: string;
  to: string;
  subject: string;
  body: string;
  status: DraftStatus;
  created_at: string;
}

export interface RunRecord {
  trip_id: string;
  at: string;
  trigger: "news" | "weather" | "replay" | "manual";
  items_in: number;
  items_kept: number;
  items_rejected: { title: string; reason: string }[];
  articles_opened: number;
  signals_saved: number;
  bands: Record<string, Band>;
  changed: boolean;
  alerted: boolean;
  plan_source: "model" | "model_retry" | "fallback" | null;
  plan_notes?: string[];
  draft_id: string | null;
  models: string[];
  tokens: { input: number; output: number };
  duration_ms: number;
}

export type Entry =
  | ({ kind: "run" } & RunRecord)
  | ({ kind: "decision" } & Decision)
  | ({ kind: "draft"; at: string } & Draft);

export interface TripResponse {
  trip: Trip;
  days: TripDay[];
  latest_decision: Decision | null;
}

export interface TimelineResponse {
  trip_id: string;
  entries: Entry[];
}

export interface ParsedDay {
  date: string;
  segment_ids: string[];
  activity: string;
}

export interface ParsedItinerary {
  label: string;
  vehicle: Vehicle | null;
  days: ParsedDay[];
}

export interface NewTrip {
  label: string;
  vehicle: Vehicle;
  start_date: string;
  days: ParsedDay[];
  chat_id?: string;
  hotel_email?: string;
}
