"""Pydantic v2 models every component exchanges. FROZEN: change only via @A with a heads-up.

Conventions
-----------
* Every datetime must be timezone-aware (naive datetimes are rejected). Store/serialize as ISO
  8601; IST sources keep their ``+05:30`` offset, ``shared.keys`` normalizes to UTC for keys.
* Unknown fields are rejected (``extra="forbid"``). When loading a DynamoDB item, drop the
  ``PK``/``SK``/``ttl`` attributes before ``Model.model_validate(...)``.
* Segment ids are validated against ``shared.corridor.SEGMENT_BY_ID``.
* Risks and confidences are floats in [0, 1].
"""

import hashlib
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from shared.corridor import SEGMENT_BY_ID

SignalStatus = Literal["open", "restricted_4x4", "one_way", "closed", "unknown"]
SourceType = Literal["police", "sachet", "imd", "news"]
Band = Literal["green", "amber", "red"]
Vehicle = Literal["2wd", "4x4"]
FeedName = Literal["openmeteo", "sachet", "imd", "news", "replay"]
DraftStatus = Literal["PENDING", "SENT", "IGNORED", "FAILED"]

RED_AT = 0.6
AMBER_AT = 0.3


def _known_segment(seg_id: str) -> str:
    if seg_id not in SEGMENT_BY_ID:
        raise ValueError(f"unknown segment id {seg_id!r} (see shared/corridor.py)")
    return seg_id


SegmentId = Annotated[str, AfterValidator(_known_segment)]
Probability = Annotated[float, Field(ge=0.0, le=1.0)]
Sha1Hex = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RoadSignal(_Contract):
    """One source's claim about the state of one or more segments."""

    segment_ids: list[SegmentId] = Field(min_length=1)
    status: SignalStatus
    reported_at: AwareDatetime  # the SOURCE's timestamp (drives recency decay), not ours
    fetched_at: AwareDatetime  # when we pulled it
    source: str  # human-readable publisher, e.g. "SACHET (NDMA)" or a news outlet's domain
    source_type: SourceType
    url: str | None = None
    evidence: str  # one-line paraphrase in our own words, never copied article text
    confidence: Probability


class Trip(_Contract):
    trip_id: str
    chat_id: str | None = None  # Telegram chat, set once the user sends /start <trip_id>
    vehicle: Vehicle
    start_date: date
    end_date: date
    label: str
    hotel_email: str | None = None  # where approved hotel drafts go (else DEMO_HOTEL_EMAIL)

    @model_validator(mode="after")
    def _dates_in_order(self) -> "Trip":
        if self.end_date < self.start_date:
            raise ValueError("end_date is before start_date")
        return self


class TripDay(_Contract):
    trip_id: str
    date: date
    # in driving order for that day; empty when the day is not on a monitored route
    segment_ids: list[SegmentId] = Field(default_factory=list)
    activity: str


class FeedItem(_Contract):
    """A raw item from a feed, after segment matching and before signal extraction."""

    item_id: Sha1Hex  # always build with feed_item_id(...)
    feed: FeedName
    title: str
    url: str | None = None
    published: AwareDatetime
    summary: str | None = None
    matched_segments: list[SegmentId]  # may be empty: irrelevant items are kept for audit


class WeatherSnapshot(_Contract):
    """Worst-checkpoint weather outlook for one segment, as fetched by the collector."""

    segment_id: SegmentId
    fetched_at: AwareDatetime
    snowfall_cm_next_12h: float = Field(ge=0)
    snowfall_cm_next_24h: float = Field(ge=0)
    min_temp_c_next_12h: float
    min_visibility_m_next_12h: float | None = None  # None when the model has no visibility
    source: Literal["openmeteo"] = "openmeteo"


Trigger = Literal["news", "weather", "replay", "manual"]


class AgentPayload(_Contract):
    """What the collector (or replay) sends to the agent runtime per trip."""

    trip_id: str
    new_items: list[FeedItem]
    replay: bool = False
    weather: list[WeatherSnapshot] = Field(default_factory=list)
    trigger: Trigger = "news"


class Decision(_Contract):
    trip_id: str
    at: AwareDatetime
    segment_risks: dict[SegmentId, Probability]
    bands: dict[SegmentId, Band]
    changed: bool  # True if any band differs from the previous decision → alert the user
    alert_text: str | None = None
    plan_b: str | None = None
    why: list[str]  # short human-readable reasons, most important first

    @model_validator(mode="after")
    def _same_segments(self) -> "Decision":
        if set(self.bands) != set(self.segment_risks):
            raise ValueError("bands and segment_risks must cover the same segments")
        return self


class RejectedItem(_Contract):
    title: Annotated[str, Field(max_length=80)]
    reason: Annotated[str, Field(max_length=80)]


class TokenUsage(_Contract):
    input: int = Field(default=0, ge=0)
    output: int = Field(default=0, ge=0)


class RunRecord(_Contract):
    """A compact record of one agent run, shown on the dashboard timeline. ``at`` is the same
    instant as the Decision that run stored, so the two can be paired."""

    trip_id: str
    at: AwareDatetime
    trigger: Trigger
    items_in: int = Field(ge=0)
    items_kept: int = Field(ge=0)  # items that yielded at least one road signal
    items_rejected: list[RejectedItem] = Field(default_factory=list, max_length=20)
    articles_opened: int = Field(default=0, ge=0)  # pages read in the cloud browser
    signals_saved: int = Field(default=0, ge=0)
    bands: dict[SegmentId, Band] = Field(default_factory=dict)
    changed: bool = False
    alerted: bool = False
    plan_source: Literal["model", "model_retry", "fallback"] | None = None
    # why a model plan was refused by the guardrail ("Model plan rejected: named Sissu, ...")
    plan_notes: list[Annotated[str, Field(max_length=160)]] = Field(
        default_factory=list, max_length=4
    )
    draft_id: str | None = None
    models: list[str] = Field(default_factory=list)
    tokens: TokenUsage = Field(default_factory=TokenUsage)
    duration_ms: int = Field(default=0, ge=0)


class Draft(_Contract):
    """An email the agent proposes (e.g. to the hotel); sent only after the user approves."""

    draft_id: str
    trip_id: str
    to: str
    subject: str
    body: str
    status: DraftStatus
    created_at: AwareDatetime
    status_reason: str | None = Field(default=None, max_length=200)  # why it is FAILED


def band_for(risk: float) -> Band:
    """Map a 0..1 risk to a traffic-light band: >=0.6 red, >=0.3 amber, else green."""
    if risk >= RED_AT:
        return "red"
    if risk >= AMBER_AT:
        return "amber"
    return "green"


def feed_item_id(url: str | None, title: str, published: datetime) -> str:
    """Stable FeedItem.item_id: sha1 of the URL, or of ``title|published-UTC-ISO`` if no URL.

    Also used as the hash in ``keys.seen_pk`` / ``keys.sig_sk`` so dedupe is consistent.
    """
    if url and url.strip():
        basis = url.strip()
    else:
        if published.tzinfo is None or published.utcoffset() is None:
            raise ValueError("published must be timezone-aware")
        basis = f"{title.strip()}|{published.astimezone(UTC).isoformat()}"
    return hashlib.sha1(basis.encode("utf-8"), usedforsecurity=False).hexdigest()
