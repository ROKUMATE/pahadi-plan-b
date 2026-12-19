"""Single-table DynamoDB key builders. FROZEN: change only via @A with a heads-up.

Table: string attributes ``PK`` / ``SK``, TTL attribute ``ttl`` (epoch seconds).

    PK               SK                        item
    ---------------  ------------------------  -------------------------------------------
    TRIP#<trip_id>   META                      Trip
    TRIP#<trip_id>   DAY#<yyyy-mm-dd>          TripDay
    TRIP#<trip_id>   DECISION#<iso>            Decision (latest = query desc, limit 1)
    TRIP#<trip_id>   DRAFT#<draft_id>          Draft
    SEG#<seg_id>     SIG#<iso>#<item_hash>     RoadSignal (one copy per segment it names)
    SEEN#<url_hash>  META                      dedupe marker for a FeedItem, with ttl

Timestamps in keys are UTC, ``YYYY-MM-DDTHH:MM:SSZ``, so SKs sort chronologically.
Must stay standard-library only: infra/ imports this module.
"""

from datetime import UTC, date, datetime

TABLE_NAME_ENV = "PPB_TABLE"
BUCKET_ENV = "PPB_BUCKET"

PK_ATTR = "PK"
SK_ATTR = "SK"
TTL_ATTR = "ttl"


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


def draft_sk(draft_id: str) -> str:
    return f"DRAFT#{draft_id}"


def seen_pk(url_hash: str) -> str:
    return f"SEEN#{url_hash}"
