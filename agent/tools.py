"""Strands tools the agent can call (owner: @A). Stubs only.

Tools read/write the single DynamoDB table using shared.keys (table name from env PPB_TABLE)
and return JSON-serializable dicts (``model.model_dump(mode="json")``).
"""

from strands import tool


@tool
def get_trip(trip_id: str) -> dict:
    """Load the Trip (vehicle, dates, Telegram chat_id).

    Args:
        trip_id: Trip identifier, e.g. "fam-manali-dec26".
    """
    raise NotImplementedError


@tool
def get_trip_days(trip_id: str) -> list[dict]:
    """Load the trip's TripDays in date order (which segments are driven on which day).

    Args:
        trip_id: Trip identifier.
    """
    raise NotImplementedError


@tool
def save_signals(signals: list[dict]) -> int:
    """Validate RoadSignals extracted from feed items and store one copy per segment.

    Args:
        signals: RoadSignal dicts; reported_at must be the source's own timestamp.

    Returns:
        Number of signals stored.
    """
    raise NotImplementedError


@tool
def get_recent_signals(segment_id: str, hours: int = 24) -> list[dict]:
    """RoadSignals for one segment reported in the last ``hours`` hours, newest first.

    Args:
        segment_id: Corridor segment id, e.g. "ATN-SIS".
        hours: Look-back window.
    """
    raise NotImplementedError


@tool
def get_weather(segment_id: str) -> dict:
    """Weather outlook for a segment: snowfall_cm_next_12h and min_temp_c.

    Args:
        segment_id: Corridor segment id.
    """
    raise NotImplementedError


@tool
def get_last_decision(trip_id: str) -> dict | None:
    """Most recent Decision for the trip, or None if this is the first run.

    Args:
        trip_id: Trip identifier.
    """
    raise NotImplementedError


@tool
def save_decision(decision: dict) -> str:
    """Validate and store a Decision; returns its sort key.

    Args:
        decision: Decision dict (segment_risks, bands, changed, alert_text, plan_b, why).
    """
    raise NotImplementedError


@tool
def send_alert(trip_id: str, text: str) -> bool:
    """Send an alert + Plan B to the trip's Telegram chat (bot token from Secrets Manager).

    Args:
        trip_id: Trip identifier (chat_id is looked up from the Trip).
        text: Message text, short enough to read at a glance.
    """
    raise NotImplementedError


@tool
def create_draft(trip_id: str, to: str, subject: str, body: str) -> dict:
    """Create a PENDING email Draft (e.g. ask the hotel to swap days) for the user to approve.

    Args:
        trip_id: Trip identifier.
        to: Recipient email address.
        subject: Email subject.
        body: Plain-text email body.
    """
    raise NotImplementedError
