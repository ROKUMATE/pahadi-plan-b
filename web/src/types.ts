export type Band = "green" | "amber" | "red";
export type Vehicle = "2wd" | "4x4";
export type DraftStatus = "PENDING" | "SENT" | "IGNORED" | "FAILED";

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
  status_reason?: string | null;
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
  segment_ids: string[]; // [] = not on a monitored route
  activity: string;
  places?: string[];
  note?: string | null;
}

export type Coverage = "full" | "partial" | "none";

export interface ParsedItinerary {
  label: string;
  vehicle: Vehicle | null;
  days: ParsedDay[];
  coverage?: Coverage;
  places?: string[];
}

/** "verified": SES will send to it. "unverified": sandbox mode would reject it. */
export type EmailStatus = "verified" | "unverified" | "invalid" | "unknown";

export interface NewTrip {
  label: string;
  vehicle: Vehicle;
  start_date: string;
  days: { date: string; segment_ids: string[]; activity: string }[];
  chat_id: string | null;
  hotel_email: string | null;
}
