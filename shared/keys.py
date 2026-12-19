"""Single-table DynamoDB key builders. FROZEN: change only via @A with a heads-up.

Table: string attributes ``PK`` / ``SK``, TTL attribute ``ttl`` (epoch seconds).

    PK               SK                        item
    ---------------  ------------------------  -------------------------------------------
    TRIP#<trip_id>   META                      Trip
    TRIP#<trip_id>   DAY#<yyyy-mm-dd>          TripDay
    TRIP#<trip_id>   DECISION#<iso>            Decision (latest = query desc, limit 1)
    TRIP#<trip_id>   DRAFT#<draft_id>          Draft
    TRIP#<trip_id>   RUN#<iso>                 RunRecord (what one agent run did), ttl RUN_TTL_DAYS
    DRAFT#<draft_id> META                      {trip_id}, to find a Draft by id (Telegram buttons)
    TRIP#<trip_id>   WXTRIG#<seg_id>           last weather-triggered wake for that segment
    SEG#<seg_id>     SIG#<iso>#<item_hash>     RoadSignal (one copy per segment it names)
    SEG#<seg_id>     WX#<iso>                  WeatherSnapshot, ttl WX_TTL_DAYS
    SEEN#<url_hash>  META                      dedupe marker for a FeedItem, with ttl

Timestamps in keys are UTC, ``YYYY-MM-DDTHH:MM:SSZ``, so SKs sort chronologically.
Must stay standard-library only: infra/ imports this module.
"""

from datetime import UTC, date, datetime, timedelta

TABLE_NAME_ENV = "PPB_TABLE"
BUCKET_ENV = "PPB_BUCKET"

PK_ATTR = "PK"
SK_ATTR = "SK"
TTL_ATTR = "ttl"

WX_TTL_DAYS = 3
RUN_TTL_DAYS = 7


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("key timestamps must be timezone-aware")
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def trip_pk(trip_id: str) -> str:
    return f"TRIP#{trip_id}"


def meta_sk() -> str:
    return "META"


def day_sk(day: date) -> str:
    return f"DAY#{day.isoformat()}"


def seg_pk(seg_id: str) -> str:
    return f"SEG#{seg_id}"


def sig_sk(reported_at: datetime, item_hash: str) -> str:
    return f"SIG#{_iso(reported_at)}#{item_hash}"


def decision_sk(at: datetime) -> str:
    return f"DECISION#{_iso(at)}"


def run_sk(at: datetime) -> str:
    return f"RUN#{_iso(at)}"


def draft_sk(draft_id: str) -> str:
    return f"DRAFT#{draft_id}"


def draft_pk(draft_id: str) -> str:
    return f"DRAFT#{draft_id}"


def seen_pk(url_hash: str) -> str:
    return f"SEEN#{url_hash}"


def wx_sk(fetched_at: datetime) -> str:
    return f"WX#{_iso(fetched_at)}"


def wxtrig_sk(seg_id: str) -> str:
    return f"WXTRIG#{seg_id}"


def ttl_in(days: float, *, now: datetime | None = None) -> int:
    """Epoch seconds ``days`` from ``now`` (default: current time), for the ``ttl`` attribute."""
    start = now if now is not None else datetime.now(UTC)
    if start.tzinfo is None or start.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return int((start + timedelta(days=days)).timestamp())
