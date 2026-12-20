# API

One Lambda (`api.handler.handler`) behind an API Gateway HTTP API (payload format 2.0). JSON in,
JSON out. Dates are `YYYY-MM-DD`; timestamps are ISO 8601 UTC.

## Base URL

The `PpbApi.ApiUrl` stack output. For example: `https://abc123.execute-api.us-east-1.amazonaws.com/`.
The web app reads it as `VITE_API_URL`.

## Authentication

- The trip, parse, email-status and replay routes have no authentication yet; this is hackathon
  scope. They are throttled (5 requests/s, burst 10). CORS allows only the Amplify site and
  `http://localhost:5173` when deployed with `-c webOrigin=...` (as the live deployment is), and
  any origin otherwise. CORS does not stop non-browser clients.
- The Telegram webhook only accepts requests whose `X-Telegram-Bot-Api-Secret-Token` header equals
  the Secrets Manager secret `ppb/telegram-webhook-secret`. `scripts/set_webhook.py` registers that
  same value with Telegram.

## Endpoints

### Trips

`POST /trips`: create a trip and its days.

```json
{
  "label": "Family winter trip",
  "vehicle": "2wd",
  "start_date": "2026-12-26",
  "days": [
    {
      "date": "2026-12-26",
      "segment_ids": ["DEL-CHD", "CHD-MANDI"],
      "activity": "Drive to Mandi"
    }
  ],
  "chat_id": "123456789",
  "hotel_email": "frontdesk@hotel.example"
}
```

- `vehicle` is `2wd` or `4x4`, and `segment_ids` are corridor ids (`shared/corridor.py`), in
  driving order. A day may have `"segment_ids": []`: it is stored and shown but not on a monitored
  route, so nothing is watched for it. At least one day needs a segment, or the call is `422`.
- `chat_id` and `hotel_email` are optional.
- Day dates must be distinct and on or after `start_date`; `end_date` is the last day.
- On success it returns `201` with `{"trip": Trip, "days": [TripDay], "hotel_email_status"}`. The
  server generates `trip_id`, e.g. `family-winter-trip-3f9a1c`. `hotel_email_status` is `null`
  (no email), `"verified"`, `"unverified"` (SES sandbox would reject it: see `GET /email-status`)
  or `"unknown"` (SES could not be asked; the trip is still created).

`GET /email-status?address=<email>`: is the address a verified SES identity (or on a verified
domain)? `200 {"status": "verified" | "unverified" | "invalid" | "unknown"}`. Read-only
(`ses:GetEmailIdentity`): it never sends mail or starts a verification. In sandbox mode SES only
sends to verified addresses, so the wizard warns about an `unverified` hotel email.

`POST /trips/parse`: body `{"text": "<pasted itinerary>"}` (1–4000 characters).

- A Bedrock Converse call on `EXTRACT_MODEL_ID` reads the text and returns a proposal. It **never
  creates a trip**: show it to the user, let them edit it, then send it to `POST /trips`.
- `200` body: `{"label", "vehicle": "2wd" | "4x4" | null, "coverage": "full" | "partial" |
"none", "places": [...], "days": [{"date", "places", "segment_ids", "note", "activity"}]}`. Days
  are sorted by date and use real corridor ids. `vehicle` is `null` unless the text says what they
  drive.
- **Coverage is checked in code, not trusted to the model.** A place counts only if it is in the
  pasted text. A day keeps only the segments its own corridor places allow (every segment between
  the first and last place named that day; for one place, the road into it, plus earlier roads in a
  chain that starts at a place the trip names). A day with no corridor place gets
  `"segment_ids": []` and `"note": "Not on a monitored route"`. `coverage` is `full` (every day
  monitored), `partial` (some) or `none`.
- The answer is validated (corridor ids, distinct dates, dates near today); on a problem the model
  gets one retry with the errors listed.
- `coverage: "none"` is `422 {"error": "Pahadi Plan B currently watches the Delhi–Manali–Atal
Tunnel–Lahaul corridor. Your route (Gwalior, Dehradun, Mussoorie) isn't covered yet.", "details":
{"coverage": "none", "places": [...]}}`.
- Errors: `400` for a bad or empty body or text over 4000 characters, `422 {"error": "could not
read that itinerary (...)"}` when the answer is still invalid, `502` when Bedrock is unavailable.

`GET /trips/{trip_id}`: returns `200` with `{"trip", "days", "latest_decision"}`.
`latest_decision` is `null` until the agent has run, and an unknown trip gives `404`.

### Decisions

`GET /trips/{trip_id}/timeline`: returns `200` with this body.

```json
{
  "trip_id": "...",
  "entries": [{"kind": "run" | "decision" | "draft", "at": "...", ...}],
  "decisions": [Decision],
  "drafts": [Draft]
}
```

- `entries` is what the dashboard shows: runs, decisions and drafts merged, newest first, at most 50. Each entry is flat: its `kind`, an `at` timestamp (a draft's `at` is its `created_at`) and
  the fields of that kind.
- A `run` entry is a `RunRecord`: `trigger`, `items_in`, `items_kept`,
  `items_rejected` (`[{title, reason}]`, each at most 80 characters), `articles_opened`,
  `signals_saved`, `bands`, `changed`, `alerted`, `plan_source`, `draft_id`, `models`,
  `tokens` (`{input, output}`), `duration_ms` and `plan_notes` (up to 4 short lines saying why the
  model's Plan B was rejected, e.g. "Model plan rejected: named Sissu, which is blocked."; empty
  when the model's plan passed). Its `at` equals the `at` of the decision that
  run stored. Runs are kept for 7 days.
- `decisions` and `drafts` (the older shape) are still returned, with the same content.
- `decisions` are newest first, at most 50.
- Every agent run stores one, including unchanged runs. Each has `at`, `bands`, `segment_risks`,
  `changed`, `why`, `alert_text` and `plan_b`.
- `alert_text` and `plan_b` are only set on runs that alerted.

`POST /replay`: body `{"trip_id": "..."}`.

- It invokes the collector Lambda asynchronously with `{"mode": "replay", "trip_id": ...}` and
  returns `202 {"status": "accepted", "trip_id"}` right away.
- The collector then runs the scripted snow event through the deployed agent, which takes about
  30–60 s. Poll the timeline for the result.
- Errors: `404` for an unknown trip, `503` if the collector isn't configured.

### Drafts

The agent writes hotel change requests as `PENDING` drafts. A draft is created by rule: when a
future day's driving uses a red segment. Drafts appear in the timeline, and only Telegram buttons
change their status:

| status    | meaning                                              |
| --------- | ---------------------------------------------------- |
| `PENDING` | waiting for the family                               |
| `SENT`    | approved and emailed through SES from `SENDER_EMAIL` |
| `IGNORED` | dismissed                                            |
| `FAILED`  | SES refused it; `status_reason` says why             |

In SES sandbox mode only verified addresses can receive mail. Approving a draft addressed to an
unverified one marks it `FAILED` (`status_reason: "this address isn't verified in demo mode"`), edits
the Telegram message to "⚠️ Couldn't send: this address isn't verified in demo mode" and shows
FAILED with the reason in the dashboard timeline. Tapping approve again does nothing.

A draft addressed to the placeholder `hotel@example.com` goes to `DEMO_HOTEL_EMAIL` instead.

### Telegram webhook

`POST /telegram/webhook` takes Telegram's `Update` JSON and handles these callback queries:

| button                 | callback_data                      | effect                                                          |
| ---------------------- | ---------------------------------- | --------------------------------------------------------------- |
| ✅ Got it              | `ack:<trip_id>:<YYYYmmddTHHMMSSZ>` | answers "Noted" and appends "✅ Acknowledged"                   |
| 📨 Ask hotel to adjust | `approve:<draft_id>`               | emails the draft, sets it `SENT` and appends "📨 Sent to hotel" |
| ❌ Ignore              | `ignore:<draft_id or ts>`          | sets the draft `IGNORED` and appends "Ignored"                  |

- **Idempotent approve:** the `PENDING → SENT` change is conditional in DynamoDB, so a second tap
  answers "Already sent" and doesn't email again. If SES fails, the draft goes back to `PENDING`.
- **Chat check:** buttons only work in the chat stored on the trip (`trip.chat_id`).
- **Responses:** after authentication the webhook always returns `200 {"ok": true}`, even if
  handling fails, so Telegram doesn't retry. A wrong or missing secret gets `401`.
- Messages other than callback queries are acknowledged and ignored for now.

## Errors

Errors use `{"error": "<message>"}`. A body that fails validation is `422`, and the message names
the failing fields and why (first three): `"invalid request body: days.1.segment_ids.0: ..."`. The
full list is in `"details": [{"loc": "days.0.segment_ids.0", "msg": "..."}]`. Unknown fields are
refused, except the parser-only `places` and `note` on a day, which `POST /trips` accepts and drops.
An empty `chat_id` or `hotel_email` (`""`) counts as not set.

| status | meaning                                                       |
| ------ | ------------------------------------------------------------- |
| `400`  | a rule the body breaks (distinct dates, a day before start)   |
| `422`  | body fails validation; the message names the field            |
| `401`  | webhook secret                                                |
| `404`  | unknown route or trip                                         |
| `500`  | unexpected (details are in CloudWatch, never in the response) |
| `503`  | not configured                                                |
