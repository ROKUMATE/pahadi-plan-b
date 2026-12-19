"""HTTP API Lambda for the web app and the Telegram webhook (owner: @B). Stubs only.

Lambda handler string: ``api.handler.handler`` (API Gateway HTTP API, payload format 2.0).
Document every route in docs/api.md before @C builds against it.
"""


def handler(event: dict, context: object) -> dict:
    """Route an API Gateway v2 event to the functions below.

    TODO(@B) suggested routes:
      GET  /trips/{trip_id}                    → Trip + TripDays
      GET  /trips/{trip_id}/decision           → latest Decision (for the web map)
      GET  /trips/{trip_id}/drafts             → Drafts
      POST /drafts/{draft_id}/send             → send via SES, status SENT
      POST /drafts/{draft_id}/ignore           → status IGNORED
      POST /telegram/webhook                   → api.telegram.handle_update
    Return {"statusCode", "headers", "body"} with JSON bodies; enable CORS for the web app.
    """
    raise NotImplementedError


def get_trip(trip_id: str) -> dict:
    """Trip plus its TripDays as JSON-ready dicts."""
    raise NotImplementedError


def get_latest_decision(trip_id: str) -> dict | None:
    """Newest Decision for a trip (query TRIP#id, SK begins_with DECISION#, descending)."""
    raise NotImplementedError


def list_drafts(trip_id: str) -> list[dict]:
    """All Drafts for a trip, newest first."""
    raise NotImplementedError


def set_draft_status(trip_id: str, draft_id: str, *, send: bool) -> dict:
    """Approve (send via api.ses and mark SENT) or ignore (mark IGNORED) a PENDING Draft."""
    raise NotImplementedError
