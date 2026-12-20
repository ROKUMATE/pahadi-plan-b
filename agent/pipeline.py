"""The agent run: deterministic orchestration around two small LLM steps.

    payload ─► EXTRACT (Nova, one call per item, ≤ MAX_ITEMS) ─► RoadSignals ─► store
            ─► scoring.assess_trip (deterministic) ─► Decision
            ─► if a band changed to amber/red: PLAN (Nova) ─► alert_text / plan_b / hotel Draft
            ─► store.put_decision ─► notifier.alert

The LLM never decides risk: it only turns text into signals and writes the advisory. Model ids
come from env (EXTRACT_MODEL_ID, PLAN_MODEL_ID) so they can be swapped without code changes;
nothing here is specific to one model family.
"""

import json
import logging
import os
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal, Protocol
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from agent.places import (
    mask_unreachable,
    off_corridor_places,
    reachable_places,
    trouble_word,
    unreachable_mentions,
)
from agent.prompts import EXTRACT_BROWSE_HINT, EXTRACT_SYSTEM, PLAN_SYSTEM
from agent.scoring import assess_trip, signal_risk, upcoming_segments, weather_risk
from shared import config
from shared.corridor import IST, SEGMENT_BY_ID, SEGMENTS
from shared.schemas import (
    AgentPayload,
    Decision,
    Draft,
    FeedItem,
    RejectedItem,
    RoadSignal,
    RunRecord,
    SignalStatus,
    SourceType,
    Trip,
    TripDay,
    WeatherSnapshot,
)
from shared.store import Store

logger = logging.getLogger(__name__)

EXTRACT_MODEL_ID = os.environ.get("EXTRACT_MODEL_ID", config.EXTRACT_MODEL_ID_DEFAULT)
PLAN_MODEL_ID = os.environ.get("PLAN_MODEL_ID", config.PLAN_MODEL_ID_DEFAULT)

MAX_ITEMS = 10  # extraction calls per run
SIGNAL_LOOKBACK = timedelta(hours=48)
FUTURE_SLACK = timedelta(minutes=10)  # reported_at further ahead than this is not trusted
ALERT_MAX_CHARS = 400
TICK_MINUTES = 30  # the collector schedule: rate(30 minutes)
EVIDENCE_MAX_CHARS = 200
HOTEL_EMAIL_ENV = "DEMO_HOTEL_EMAIL"
HOTEL_EMAIL_PLACEHOLDER = "hotel@example.com"

# On-demand USD per 1M tokens (input, output), us-east-1, from the AWS Price List API
# (AmazonBedrock offer, 2026-12-19). An estimate for the run report, not a bill.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "amazon.nova-2-lite-v1:0": (0.33, 2.75),
    "amazon.nova-pro-v1:0": (0.80, 3.20),
}
_FEED_PRIORITY = {"sachet": 0, "imd": 0, "replay": 0, "news": 1}
_DEFAULT_SOURCE = {"sachet": "SACHET (NDMA)", "imd": "IMD", "replay": "replay"}
_SEGMENT_ORDER = {seg["id"]: i for i, seg in enumerate(SEGMENTS)}


# --- LLM-facing schemas ------------------------------------------------------------------------


class ExtractedSignal(BaseModel):
    """What the model returns per claim. Looser than RoadSignal on purpose (segment ids and
    reported_at are plain strings) so one bad value drops one signal, not the whole answer;
    ``to_road_signals`` validates and converts."""

    segment_ids: list[str]
    status: SignalStatus
    reported_at: str = Field(description="ISO 8601 with offset, or empty if unknown")
    source: str
    source_type: SourceType
    evidence: str = Field(description="one short line in your own words")
    confidence: float = Field(description="0 to 1")


class ExtractionResult(BaseModel):
    is_road_status_report: bool
    reason: str
    signals: list[ExtractedSignal] = Field(default_factory=list)


class AlertPlan(BaseModel):
    alert_text: str = Field(description="at most 400 characters, plain text")
    plan_b: str
    hotel_request: str | None = Field(
        default=None, description="email body to the hotel, or null if no change is needed"
    )


# --- Run report --------------------------------------------------------------------------------


class ModelUsage(BaseModel):
    model_id: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    approx_cost_usd: float | None = None


class ItemOutcome(BaseModel):
    item_id: str
    feed: str
    title: str
    is_report: bool | None = None  # None: extraction failed
    reason: str = ""
    signals: int = 0


PlanSource = Literal["model", "model_retry", "fallback"]


class RunReport(BaseModel):
    trip_id: str
    trigger: str
    items_in: int = 0
    items_considered: int = 0
    items_kept: int = 0
    signals_saved: int = 0
    signals_dropped: int = 0
    bands: dict[str, str] = Field(default_factory=dict)
    changed: bool = False
    alerted: bool = False
    plan_source: PlanSource | None = None
    draft_id: str | None = None
    decision_at: datetime | None = None
    alert_text: str | None = None
    plan_b: str | None = None
    items: list[ItemOutcome] = Field(default_factory=list)
    usage: list[ModelUsage] = Field(default_factory=list)
    articles_opened: int = 0
    plan_notes: list[str] = Field(default_factory=list)  # why a model plan was rejected
    timings_s: dict[str, float] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)


@dataclass
class Usage:
    """Token usage of one LLM step (possibly several model calls)."""

    model_id: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    articles_opened: int = 0  # read_article calls (cloud browser)


def approx_cost(model_id: str, input_tokens: int, output_tokens: int) -> float | None:
    base = model_id.split(".", 1)[1] if model_id.startswith(("us.", "eu.", "apac.")) else model_id
    base = base.removeprefix("global.")
    price = PRICES_PER_MTOK.get(base)
    if price is None:
        return None
    return round((input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, 6)


def _add_usage(report: RunReport, usage: Usage) -> None:
    row = next((u for u in report.usage if u.model_id == usage.model_id), None)
    if row is None:
        row = ModelUsage(model_id=usage.model_id)
        report.usage.append(row)
    row.calls += usage.calls
    row.input_tokens += usage.input_tokens
    row.output_tokens += usage.output_tokens
    row.seconds = round(row.seconds + usage.seconds, 2)
    report.articles_opened += usage.articles_opened
    row.approx_cost_usd = approx_cost(row.model_id, row.input_tokens, row.output_tokens)


# --- Model calls (the only code that talks to Bedrock) ------------------------------------------


def bedrock_model(model_id: str, *, max_tokens: int, temperature: float | None = None) -> Any:
    """A Strands BedrockModel pinned to config.REGION. Only family-neutral parameters."""
    from strands.models.bedrock import BedrockModel

    params: dict[str, Any] = {"model_id": model_id, "max_tokens": max_tokens}
    if temperature is not None:
        params["temperature"] = temperature
    return BedrockModel(region_name=config.REGION, **params)


def _structured_call(
    model_id: str,
    system_prompt: str,
    prompt: str,
    output_model: type[BaseModel],
    *,
    max_tokens: int,
    temperature: float | None,
    tools: list | None = None,
) -> tuple[Any, Usage]:
    from strands import Agent

    started = time.perf_counter()
    agent = Agent(  # fresh agent per call: no history carries over between items
        model=bedrock_model(model_id, max_tokens=max_tokens, temperature=temperature),
        system_prompt=system_prompt,
        tools=tools or [],
        callback_handler=None,  # don't stream model text to stdout
    )
    result = agent(prompt, structured_output_model=output_model)
    totals = result.metrics.accumulated_usage
    usage = Usage(
        model_id=model_id,
        calls=max(1, result.metrics.cycle_count),
        input_tokens=int(totals.get("inputTokens", 0)),
        output_tokens=int(totals.get("outputTokens", 0)),
        seconds=time.perf_counter() - started,
        articles_opened=_tool_calls(result.metrics, "read_article"),
    )
    return result.structured_output, usage


def _tool_calls(metrics: Any, name: str) -> int:
    tool = (getattr(metrics, "tool_metrics", None) or {}).get(name)
    return int(getattr(tool, "call_count", 0) or 0)


def extract_prompt(item: FeedItem, now: datetime) -> str:
    data = {
        "feed": item.feed,
        "title": item.title,
        "published": item.published.isoformat(),
        "url": item.url,
        "summary": item.summary,
        "matched_segments_hint": item.matched_segments,
    }
    return (
        f"NOW: {now.astimezone(IST).isoformat(timespec='minutes')}\n"
        "matched_segments_hint comes from keyword matching and may be wrong.\n"
        f"<item>\n{json.dumps(data, ensure_ascii=False, indent=1)}\n</item>"
    )


def extract_item(
    item: FeedItem, now: datetime, use_browser: bool
) -> tuple[ExtractionResult, Usage]:
    """EXTRACT step for one item on EXTRACT_MODEL_ID."""
    from agent.tools import read_article

    browse = use_browser and not item.summary and bool(item.url)
    prompt = extract_prompt(item, now)
    if browse:
        prompt += "\n" + EXTRACT_BROWSE_HINT
    return _structured_call(
        EXTRACT_MODEL_ID,
        EXTRACT_SYSTEM,
        prompt,
        ExtractionResult,
        max_tokens=1500,
        temperature=0.0,
        tools=[read_article] if browse else None,
    )


def plan_alert(context: dict[str, Any], feedback: str | None = None) -> tuple[AlertPlan, Usage]:
    """PLAN step on PLAN_MODEL_ID. ``feedback`` carries the validation errors of a first try."""
    prompt = "<trip>\n" + json.dumps(context, ensure_ascii=False, indent=1) + "\n</trip>"
    if feedback:
        prompt += (
            "\n\nYour previous answer was rejected for these reasons. Write it again and fix "
            f"them:\n{feedback}"
        )
    return _structured_call(
        PLAN_MODEL_ID, PLAN_SYSTEM, prompt, AlertPlan, max_tokens=1200, temperature=0.2
    )


Extractor = Callable[[FeedItem, datetime, bool], tuple[ExtractionResult, Usage]]
Planner = Callable[[dict[str, Any], str | None], tuple[AlertPlan, Usage]]


class Notifier(Protocol):
    def alert(self, trip: Trip, decision: Decision, draft: Draft | None) -> None: ...


# --- Deterministic glue ------------------------------------------------------------------------


def select_items(items: list[FeedItem], limit: int = MAX_ITEMS) -> list[FeedItem]:
    """Official feeds and replay before news, newest first, at most ``limit``."""
    ordered = sorted(items, key=lambda i: (_FEED_PRIORITY.get(i.feed, 1), -i.published.timestamp()))
    return ordered[:limit]


def _one_line(text: str, limit: int) -> str:
    line = " ".join(text.split())
    if len(line) <= limit:
        return line
    return line[: limit - 1].rsplit(" ", 1)[0] + "…"


def _reported_at(raw: str, item: FeedItem, now: datetime) -> datetime:
    try:
        value = datetime.fromisoformat(raw.strip())
    except (ValueError, AttributeError):
        return item.published
    if value.tzinfo is None or value.utcoffset() is None or value > now + FUTURE_SLACK:
        return item.published
    return value


def _source(raw: str, item: FeedItem) -> str:
    if raw.strip():
        return raw.strip()[:120]
    if item.feed in _DEFAULT_SOURCE:
        return _DEFAULT_SOURCE[item.feed]
    return urlparse(item.url).netloc if item.url else "news"


def to_road_signals(
    item: FeedItem, result: ExtractionResult, now: datetime
) -> tuple[list[RoadSignal], int]:
    """Validate the model's signals: drop any with an unknown segment id or older than
    SIGNAL_LOOKBACK, force source_type from the feed, fall back to item.published for a
    missing/odd reported_at, keep evidence to one line, snap confidence to 0.5/0.7/0.9.
    Returns (signals, dropped)."""
    if not result.is_road_status_report:
        return [], 0
    kept: list[RoadSignal] = []
    dropped = 0
    for raw in result.signals:
        segs = list(dict.fromkeys(s.strip().upper() for s in raw.segment_ids))
        evidence = _one_line(raw.evidence, EVIDENCE_MAX_CHARS)
        reported_at = _reported_at(raw.reported_at, item, now)
        if (
            not segs
            or any(s not in SEGMENT_BY_ID for s in segs)
            or not evidence
            or reported_at < now - SIGNAL_LOOKBACK  # stale: scoring would ignore it anyway
        ):
            dropped += 1
            continue
        if item.feed in ("sachet", "imd"):
            source_type: SourceType = item.feed
        else:
            source_type = "police" if raw.source_type == "police" else "news"
        kept.append(
            RoadSignal(
                segment_ids=sorted(segs, key=_SEGMENT_ORDER.__getitem__),
                status=raw.status,
                reported_at=reported_at,
                fetched_at=now,
                source=_source(raw.source, item),
                source_type=source_type,
                url=item.url,
                evidence=evidence,
                confidence=snap_confidence(raw.confidence),
            )
        )
    return kept, dropped


# Coarse confidence levels: the model's 0.85 vs 0.9 is noise, and snapping it keeps bands from
# flip-flopping between otherwise identical runs.
CONFIDENCE_LEVELS = (0.5, 0.7, 0.9)


def snap_confidence(value: float) -> float:
    """Nearest of CONFIDENCE_LEVELS (ties go up)."""
    return min(CONFIDENCE_LEVELS, key=lambda level: (abs(level - value), -level))


STATUS_WORDS = {
    "closed": "closed",
    "restricted_4x4": "open only to 4x4 vehicles",
    "one_way": "one-way traffic only",
    "open": "open",
    "unknown": "hazard warning, road status unknown",
}
BAND_WORDS = {"red": "avoid", "amber": "caution", "green": "clear"}
CONDITION_WORDS = {  # for the fallback alert: "<day>, <segment>: reported closed (who, when)"
    "closed": "reported closed",
    "restricted_4x4": "reported open only to 4x4 vehicles",
    "one_way": "reported one-way traffic only",
    "open": "reported open",
    "unknown": "hazard warning in force",
}
VEHICLE_WORDS = {"2wd": "a two-wheel-drive car", "4x4": "a 4x4"}
MAX_PLAN_EVIDENCE = 8


def ago(then: datetime, now: datetime) -> str:
    """'just now', '12 min ago', '3 h ago', '2 days ago'."""
    minutes = max(0, round((now - then).total_seconds() / 60))
    if minutes < 2:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{round(minutes / 60)} h ago"
    return f"{round(minutes / 1440)} days ago"


def _segment_names(seg_ids: list[str]) -> str:
    return " / ".join(SEGMENT_BY_ID[s]["name"] for s in seg_ids)


def report_line(sig: RoadSignal, now: datetime) -> str:
    """'Atal Tunnel (N) → Sissu: closed. <evidence> (Lahaul-Spiti Police, 12 min ago)'."""
    return (
        f"{_segment_names(sig.segment_ids)}: {STATUS_WORDS[sig.status]}. {sig.evidence} "
        f"({sig.source}, {ago(sig.reported_at, now)})"
    )


def weather_line(wx: WeatherSnapshot) -> str | None:
    if weather_risk(wx) <= 0:
        return None
    bits = []
    if wx.snowfall_cm_next_12h > 0:
        bits.append(f"{wx.snowfall_cm_next_12h:.0f} cm of snow forecast in the next 12 h")
    if wx.min_temp_c_next_12h < 0:
        bits.append(f"low of {wx.min_temp_c_next_12h:.0f} °C (icy roads likely)")
    if wx.min_visibility_m_next_12h is not None and wx.min_visibility_m_next_12h < 1000:
        bits.append(f"visibility down to {wx.min_visibility_m_next_12h:.0f} m")
    if not bits:
        return None
    return f"{SEGMENT_BY_ID[wx.segment_id]['name']}: {', '.join(bits)} (forecast)"


def red_future_days(days: list[TripDay], decision: Decision, now: datetime) -> list[TripDay]:
    """Days after today whose planned driving uses a segment that is red in this decision."""
    today = now.astimezone(IST).date()
    return [
        d
        for d in days
        if d.date > today and any(decision.bands.get(s) == "red" for s in d.segment_ids)
    ]


def safe_stops(days: list[TripDay], decision: Decision, now: datetime) -> list[str]:
    """Where to wait, per remaining day with trouble: the stop before its first bad segment."""
    today = now.astimezone(IST).date()
    stops = []
    for d in days:
        bad = [s for s in d.segment_ids if decision.bands.get(s, "green") != "green"]
        if d.date >= today and bad and SAFE_STOP[bad[0]] not in stops:
            stops.append(SAFE_STOP[bad[0]])
    return stops


def next_check(trigger: str, now: datetime) -> str:
    """When the agent looks again, in IST. A scheduled run happens on a tick, so the next one is
    exactly one period away; a replay can land anywhere in the period, so "by" is the honest
    word."""
    at = (now + timedelta(minutes=TICK_MINUTES)).astimezone(IST)
    return f"{'by' if trigger == 'replay' else 'at'} {at:%H:%M} IST"


def _later_clear_day(days: list[TripDay], decision: Decision, after: TripDay) -> TripDay | None:
    """The first day after ``after`` whose planned roads are all clear: a swap candidate."""
    return next(
        (
            d
            for d in days
            if d.date > after.date
            and d.segment_ids  # a day off the monitored route is not a known-clear road
            and all(decision.bands.get(s) == "green" for s in d.segment_ids)
        ),
        None,
    )


def affected_plans(days: list[TripDay], decision: Decision, now: datetime) -> list[dict]:
    """The remaining planned activities that run into trouble, for the PLAN step. The activity is
    shown with places the plan may not name masked out ("Snow day at [affected place]")."""
    today = now.astimezone(IST).date()
    stops = safe_stops(days, decision, now)
    plans = []
    for d in days:
        bad = [s for s in d.segment_ids if decision.bands.get(s, "green") != "green"]
        if d.date < today or not bad:
            continue
        plan: dict[str, Any] = {
            "day": d.date.strftime("%a %d %b"),
            "refer_to_it_as": f"{d.date:%A}'s plan",
            "planned": mask_unreachable(d.activity, decision.bands, stops),
            "wait_in": SAFE_STOP[bad[0]],
        }
        swap = _later_clear_day(days, decision, d)
        if swap:
            plan["swap_with"] = f"{swap.date:%A}'s plan (clear road)"
        plans.append(plan)
    return plans


def plan_context(
    trip: Trip,
    days: list[TripDay],
    decision: Decision,
    now: datetime,
    signals: list[RoadSignal] = (),
    weather: list[WeatherSnapshot] = (),
    trigger: str = "news",
) -> dict:
    """What the PLAN step sees, all in plain words (no ids, codes or numbers it could echo):
    the remaining days with a status per segment and a safe stop, the newest reports on affected
    segments ("source, 12 min ago") and the weather behind any amber/red band."""
    today = now.astimezone(IST).date()
    bad = {s for s, band in decision.bands.items() if band != "green"}
    hotel_days = {d.date for d in red_future_days(days, decision, now)}
    reports = [
        report_line(sig, now)
        for sig in sorted(signals, key=lambda x: x.reported_at, reverse=True)
        if bad & set(sig.segment_ids)
    ][:MAX_PLAN_EVIDENCE]
    forecasts = [
        line for wx in weather if wx.segment_id in bad and (line := weather_line(wx)) is not None
    ]
    return {
        "now": now.astimezone(IST).strftime("%a %d %b, %H:%M IST"),
        "trip": {"label": trip.label, "vehicle": VEHICLE_WORDS[trip.vehicle]},
        "remaining_days": [
            _day_context(d, decision, d.date in hotel_days) for d in days if d.date >= today
        ],
        "affected_plans": affected_plans(days, decision, now),
        "next_check": next_check(trigger, now),
        "reports": reports,
        "weather": forecasts,
        # the only places plan_b may name: reached over clear road, or the safe stop to wait in
        "places_you_may_name": reachable_places(decision.bands, safe_stops(days, decision, now)),
    }


def _day_context(day: TripDay, decision: Decision, hotel_change: bool) -> dict:
    bad = [s for s in day.segment_ids if decision.bands.get(s, "green") != "green"]
    context: dict[str, Any] = {
        "day": day.date.strftime("%a %d %b"),
        "activity": day.activity,
        "segments": [
            {"name": SEGMENT_BY_ID[s]["name"], "status": BAND_WORDS[decision.bands.get(s, "green")]}
            for s in day.segment_ids
        ],
    }
    if bad:
        context["safe_stop"] = SAFE_STOP[bad[0]]
    if hotel_change:
        context["hotel_change_needed"] = True
    return context


# Deterministic style guard for what the family reads. Internal codes and numbers make the alert
# look machine-made; certainty words overstate what a news report can tell us.
_SEGMENT_IDS = "|".join(re.escape(seg["id"]) for seg in SEGMENTS)
BANNED_TOKENS = re.compile(
    rf"restricted_4x4|one_way|confidence|\b2\s?wd\b|\b(?:{_SEGMENT_IDS})\b", re.IGNORECASE
)
OVERCONFIDENT = re.compile(
    r"\bcannot\b|\bcan not\b|\bwill not be able\b|\bimpossible\b|\bguarantee(?:d|s)?\b",
    re.IGNORECASE,
)


def style_problems(field: str, text: str) -> list[str]:
    problems = []
    codes = sorted({m.group(0) for m in BANNED_TOKENS.finditer(text)})
    if codes:
        problems.append(
            f"{field} uses internal codes or numbers ({', '.join(codes)}): write plain words, "
            'e.g. "open only to 4x4 vehicles", "two-wheel-drive car", the segment name'
        )
    certain = sorted({m.group(0).lower() for m in OVERCONFIDENT.finditer(text)})
    if certain:
        problems.append(
            f'{field} sounds too certain ({", ".join(certain)}): say "reports say", '
            '"likely" or "may not be possible" instead'
        )
    return problems


def check_plan(
    plan: AlertPlan, bands: dict[str, str] | None = None, stops: list[str] | None = None
) -> list[str]:
    """Problems that make a model-written plan unusable; empty means it's fine. With ``bands``,
    plan_b may also not name a place that is only reachable over an amber or red segment
    (alert_text may: it has to name the affected stretch)."""
    problems = []
    if not plan.alert_text.strip():
        problems.append("alert_text is empty")
    if len(plan.alert_text) > ALERT_MAX_CHARS:
        problems.append(f"alert_text is {len(plan.alert_text)} characters; the limit is 400")
    if not plan.plan_b.strip():
        problems.append("plan_b is empty")
    off = off_corridor_places(plan.plan_b)
    if off:
        problems.append(
            f"plan_b names places outside the corridor: {', '.join(off)}. "
            "Use only the places listed in the instructions."
        )
    blocked = unreachable_mentions(plan.plan_b, bands, stops or []) if bands else []
    if blocked:
        problems.append(
            f"plan_b names places that are only reachable over a road with trouble: "
            f"{', '.join(blocked)}. Name only places from places_you_may_name."
        )
    problems += style_problems("alert_text", plan.alert_text)
    problems += style_problems("plan_b", plan.plan_b)
    return problems


# Where to wait when a segment is bad: the last sensible stop before it (never inside a tunnel).
SAFE_STOP = {
    "DEL-CHD": "Delhi",
    "CHD-MANDI": "Chandigarh",
    "MANDI-KUL": "Mandi",
    "KUL-MNL": "Kullu",
    "MNL-SOL": "Manali",
    "SOL-ATS": "Solang",
    "ATN-SIS": "Solang",
    "SIS-KEY": "Sissu",
}


def _worst_condition(
    seg_id: str,
    vehicle: str,
    signals: list[RoadSignal],
    weather: list[WeatherSnapshot],
    now: datetime,
    with_source: bool,
) -> str:
    touching = [s for s in signals if seg_id in s.segment_ids]
    if touching:
        top = max(touching, key=lambda s: (signal_risk(s, now, vehicle), s.reported_at))
        words = CONDITION_WORDS[top.status]
        return f"{words} ({top.source}, {ago(top.reported_at, now)})" if with_source else words
    wx = next((w for w in weather if w.segment_id == seg_id), None)
    if wx is not None and (line := weather_line(wx)) is not None:
        return line.split(": ", 1)[1]
    return "risky conditions reported"


def _names(seg_ids: list[str]) -> str:
    return ", ".join(SEGMENT_BY_ID[s]["name"] for s in seg_ids)


def fallback_plan(
    trip: Trip,
    days: list[TripDay],
    decision: Decision,
    now: datetime,
    signals: list[RoadSignal] = (),
    weather: list[WeatherSnapshot] = (),
    trigger: str = "news",
) -> AlertPlan:
    """Deterministic advisory used when the model's plan fails twice. Still specific: it names
    the affected day and activity and the stretches to avoid (alert_text may), tells the family
    where to wait, when the agent looks again and what to do if the road reopens or not. plan_b
    names only the safe stop, so it passes the same reachability check as a model plan."""
    bad = [s for s in decision.bands if decision.bands[s] != "green"]
    worst = max(bad, key=lambda s: (decision.segment_risks[s], -_SEGMENT_ORDER[s]))
    today = now.astimezone(IST).date()
    day = next((d for d in days if d.date >= today and worst in d.segment_ids), None)
    first_bad = next((s for s in day.segment_ids if s in bad), worst) if day else worst
    stop = SAFE_STOP[first_bad]
    when = day.date.strftime("%a %d %b") if day else "Coming days"
    its = f"{day.date:%A}'s plan" if day else "the affected plan"
    checks = next_check(trigger, now)
    swap = _later_clear_day(days, decision, day) if day else None
    otherwise = (
        f"swap it with {swap.date:%A}'s plan, which uses only clear road"
        if swap
        else f"stay in {stop} and move it to another day"
    )
    plan_b = (
        f"Wait in {stop} for now and keep {its} on hold. The agent checks again {checks}: if the "
        f"police or district administration report the road beyond {stop} open by then, you can "
        f"still go ahead with {its}; otherwise {otherwise}. Follow all police instructions."
    )
    on_day = [s for s in (day.segment_ids if day else bad) if s in bad and s != worst]
    avoid = [s for s in on_day if decision.bands[s] == "red"]
    care = [s for s in on_day if decision.bands[s] == "amber"]
    plan = AlertPlan(alert_text="", plan_b=plan_b)
    # fullest wording first; a source name or the family's own activity text could itself trip the
    # style check, so drop them one at a time until it passes
    for with_activity in (True, False):
        for with_source in (True, False):
            condition = _worst_condition(worst, trip.vehicle, signals, weather, now, with_source)
            parts = [f"{when}, {SEGMENT_BY_ID[worst]['name']}: {condition}."]
            if day and with_activity:
                parts.append(
                    f"Your plan for that day (“{_one_line(day.activity, 90)}”) may need to change."
                )
            else:
                parts.append("Plans for that day may need to change.")
            if avoid:
                parts.append(f"Also avoid: {_names(avoid)}.")
            if care:
                parts.append(f"Take care on: {_names(care)}.")
            parts.append("Advisory only; follow police instructions.")
            alert = " ".join(parts)
            if len(alert) > ALERT_MAX_CHARS:  # many stretches: keep the facts, drop the extras
                alert = " ".join(parts[:2] + parts[-1:])
            plan = AlertPlan(alert_text=_one_line(alert, ALERT_MAX_CHARS), plan_b=plan_b)
            if not check_plan(plan, decision.bands, safe_stops(days, decision, now)):
                return plan
    return plan


def rejection_reasons(plan: AlertPlan, bands: dict[str, str], stops: list[str]) -> str:
    """A short, plain statement of why check_plan refused a plan, for the run record: "named
    Sissu, which is blocked". Mirrors check_plan's rules; the full text goes to the log."""
    reasons = []
    if not plan.alert_text.strip() or not plan.plan_b.strip():
        reasons.append("left a field empty")
    if len(plan.alert_text) > ALERT_MAX_CHARS:
        reasons.append("alert was over 400 characters")
    blocked = unreachable_mentions(plan.plan_b, bands, stops)
    # "Solang Nala" also matches the alias "Solang": report the longer name only
    blocked = [pl for pl in blocked if not any(pl != o and pl in o for o in blocked)]
    for word in ("blocked", "affected"):
        names = [pl for pl in blocked if trouble_word(pl, bands) == word]
        if names:
            verb = "is" if len(names) == 1 else "are"
            reasons.append(f"named {' and '.join(names)}, which {verb} {word}")
    off = off_corridor_places(plan.plan_b)
    if off:
        reasons.append(f"named {' and '.join(off)}, off the corridor")
    styled = style_problems("alert_text", plan.alert_text) + style_problems("plan_b", plan.plan_b)
    if any("internal codes" in p for p in styled):
        reasons.append("used internal codes")
    if any("too certain" in p for p in styled):
        reasons.append("sounded too certain")
    return "; ".join(reasons) or "failed the style check"


def make_plan(
    planner: Planner,
    trip: Trip,
    days: list[TripDay],
    decision: Decision,
    now: datetime,
    report: RunReport,
    signals: list[RoadSignal] = (),
    weather: list[WeatherSnapshot] = (),
) -> tuple[AlertPlan, PlanSource]:
    """PLAN with a guard: validate, retry once with the problems, then fall back to a template.
    Each rejection is noted in ``report.plan_notes`` so the timeline can show the guardrail."""
    context = plan_context(trip, days, decision, now, signals, weather, report.trigger)
    stops = safe_stops(days, decision, now)
    feedback: str | None = None
    for source, label in (("model", "Model plan"), ("model_retry", "Retry")):
        try:
            plan, usage = planner(context, feedback)
            _add_usage(report, usage)
        except Exception as exc:
            logger.exception("plan step failed")
            report.errors.append(f"plan ({source}): {exc!r}"[:300])
            report.plan_notes.append(f"{label} failed: {type(exc).__name__}.")
            feedback = f"- the previous attempt failed: {type(exc).__name__}"
            continue
        problems = check_plan(plan, decision.bands, stops)
        if not problems:
            return plan, source  # type: ignore[return-value]
        report.errors.append(f"plan ({source}) rejected: {'; '.join(problems)}"[:300])
        report.plan_notes.append(
            f"{label} rejected: {rejection_reasons(plan, decision.bands, stops)}."
        )
        feedback = "\n".join(f"- {p}" for p in problems)
    report.plan_notes.append("Used the safe template instead.")
    plan = fallback_plan(trip, days, decision, now, signals, weather, report.trigger)
    return plan, "fallback"


def hotel_request_text(
    model_text: str | None, trip: Trip, hotel_days: list[TripDay], decision: Decision
) -> str:
    """The model's wording if it wrote a clean one, else a template sentence."""
    if model_text and model_text.strip() and not BANNED_TOKENS.search(model_text):
        return model_text.strip()
    parts = []
    for d in hotel_days:
        red = [s for s in d.segment_ids if decision.bands.get(s) == "red"]
        parts.append(
            f"{d.date:%a %d %b} ({d.activity.rstrip('.')}; road reports for {_segment_names(red)})"
        )
    return (
        "Hello,\n\n"
        f"We are staying with you during our trip ({trip.label}). Current road reports suggest "
        f"our plan for {'; '.join(parts)} may not be possible. Could you please help us adjust "
        "our booking or arrangements for that day, for example moving an excursion or keeping "
        "the room an extra night if we need it?\n\nThank you."
    )


def make_draft(trip: Trip, body: str, now: datetime) -> Draft:
    return Draft(
        draft_id=secrets.token_hex(6),  # short: Telegram callback_data is capped at 64 bytes
        trip_id=trip.trip_id,
        to=trip.hotel_email or os.environ.get(HOTEL_EMAIL_ENV) or HOTEL_EMAIL_PLACEHOLDER,
        subject=f"Change request: {trip.label}"[:150],
        body=body.strip(),
        status="PENDING",
        created_at=now,
    )


# --- The run -----------------------------------------------------------------------------------


def run(
    payload: AgentPayload,
    store: Store,
    notifier: Notifier,
    now: datetime,
    use_browser: bool = False,
    *,
    extract: Extractor | None = None,
    plan: Planner | None = None,
) -> RunReport:
    """One agent run for one trip. Never raises for a bad item, model or notifier failure: those
    go into ``report.errors``. Nothing is sent to third parties (hotel emails stay drafts)."""
    extract = extract or extract_item  # looked up at call time, so tests can patch them
    plan = plan or plan_alert
    started = time.perf_counter()
    report = RunReport(
        trip_id=payload.trip_id, trigger=payload.trigger, items_in=len(payload.new_items)
    )
    if payload.weather:
        store.save_weather(payload.weather)
    trip = store.get_trip(payload.trip_id)
    if trip is None:
        report.errors.append(f"unknown trip {payload.trip_id!r}")
        return report

    # EXTRACT. Items published before the lookback can't affect scoring: skip them without a
    # model call (the model is not reliable at noticing that an article is old).
    t = time.perf_counter()
    cutoff = now - SIGNAL_LOOKBACK
    for item in payload.new_items:
        if item.published < cutoff:
            reason = f"published {item.published:%Y-%m-%d}, older than 48 h: skipped, no model call"
            report.items.append(
                ItemOutcome(
                    item_id=item.item_id,
                    feed=item.feed,
                    title=item.title[:120],
                    is_report=False,
                    reason=reason,
                )
            )
    items = select_items([i for i in payload.new_items if i.published >= cutoff])
    report.items_considered = len(items)
    signals: list[RoadSignal] = []
    for item in items:
        outcome = ItemOutcome(item_id=item.item_id, feed=item.feed, title=item.title[:120])
        report.items.append(outcome)
        try:
            result, usage = extract(item, now, use_browser)
        except Exception as exc:
            logger.exception("extract failed for %s", item.item_id)
            report.errors.append(f"extract {item.item_id[:8]}: {exc!r}"[:300])
            continue
        _add_usage(report, usage)
        kept, dropped = to_road_signals(item, result, now)
        outcome.is_report = result.is_road_status_report
        outcome.reason = _one_line(result.reason, 200)
        outcome.signals = len(kept)
        report.signals_dropped += dropped
        if kept:
            report.items_kept += 1
            signals.extend(kept)
    report.timings_s["extract"] = round(time.perf_counter() - t, 2)

    # SCORE
    if signals:
        report.signals_saved = store.put_signals(signals)
    days = store.get_trip_days(trip.trip_id)
    upcoming = upcoming_segments(trip, days, now)
    recent = store.signals_for_segments(upcoming, now - SIGNAL_LOOKBACK)
    weather = list(store.latest_weather(upcoming).values())
    decision = assess_trip(
        trip, days, recent, weather, now, previous=store.latest_decision(trip.trip_id)
    )

    # PLAN (only when something changed and something is not green)
    draft: Draft | None = None
    needs_alert = decision.changed and any(b != "green" for b in decision.bands.values())
    if needs_alert:
        t = time.perf_counter()
        alert_plan, report.plan_source = make_plan(
            plan, trip, days, decision, now, report, recent, weather
        )
        decision = decision.model_copy(
            update={"alert_text": alert_plan.alert_text, "plan_b": alert_plan.plan_b}
        )
        # Hotel draft by rule, not by the model's choice: a FUTURE day's driving uses a red
        # segment. The model only words it (template if it didn't).
        hotel_days = red_future_days(days, decision, now)
        if hotel_days:
            body = hotel_request_text(alert_plan.hotel_request, trip, hotel_days, decision)
            draft = make_draft(trip, body, now)
            store.put_draft(draft)
            report.draft_id = draft.draft_id
        report.timings_s["plan"] = round(time.perf_counter() - t, 2)

    store.put_decision(decision)  # always: the timeline shows unchanged runs too
    report.bands, report.changed, report.decision_at = dict(decision.bands), decision.changed, now
    report.alert_text, report.plan_b = decision.alert_text, decision.plan_b

    if needs_alert:
        try:
            notifier.alert(trip, decision, draft)
            report.alerted = True
        except Exception as exc:
            logger.exception("notifier failed for %s", trip.trip_id)
            report.errors.append(f"notify: {exc}"[:300])
    report.timings_s["total"] = round(time.perf_counter() - started, 2)
    try:  # the dashboard timeline reads this; it must never fail the run
        store.put_run(run_record(report, now))
    except Exception as exc:
        logger.exception("could not store the run record for %s", trip.trip_id)
        report.errors.append(f"run record: {exc}"[:300])
    return report


def run_record(report: RunReport, at: datetime) -> RunRecord:
    """The compact, stored version of a RunReport (titles and reasons cut to 80 characters)."""
    rejected = [
        RejectedItem(title=_one_line(o.title, 80), reason=_one_line(o.reason, 80))
        for o in report.items
        if o.is_report is False
    ]
    return RunRecord(
        trip_id=report.trip_id,
        at=at,
        trigger=report.trigger,
        items_in=report.items_in,
        items_kept=report.items_kept,
        items_rejected=rejected[:20],
        articles_opened=report.articles_opened,
        signals_saved=report.signals_saved,
        bands=report.bands,
        changed=report.changed,
        alerted=report.alerted,
        plan_source=report.plan_source,
        plan_notes=[_one_line(n, 160) for n in report.plan_notes][:4],
        draft_id=report.draft_id,
        models=[u.model_id for u in report.usage],
        tokens={
            "input": sum(u.input_tokens for u in report.usage),
            "output": sum(u.output_tokens for u in report.usage),
        },
        duration_ms=round(report.timings_s.get("total", 0.0) * 1000),
    )


def format_report(report: RunReport) -> str:
    """Compact human-readable summary for the CLIs."""
    lines = [
        f"Agent run for {report.trip_id} (trigger={report.trigger})",
        f"items: {report.items_in} in, {report.items_considered} considered, "
        f"{report.items_kept} kept; signals: {report.signals_saved} saved, "
        f"{report.signals_dropped} dropped",
    ]
    for o in report.items:
        verdict = {True: "report", False: "skip", None: "ERROR"}[o.is_report]
        lines.append(f"  [{o.feed}] {verdict:6} {o.signals} sig  {o.title[:70]}")
        if o.reason:
            lines.append(f"           ↳ {o.reason[:110]}")
    bands = ", ".join(f"{s}={b}" for s, b in report.bands.items()) or "(no upcoming segments)"
    lines.append(f"bands: {bands}")
    lines.append(
        f"changed: {report.changed}  alerted: {report.alerted}  plan: {report.plan_source}  "
        f"draft: {report.draft_id}"
    )
    if report.alert_text:
        lines += [f"alert: {report.alert_text}", f"plan B: {report.plan_b}"]
    for u in report.usage:
        cost = "n/a" if u.approx_cost_usd is None else f"${u.approx_cost_usd:.5f}"
        lines.append(
            f"model {u.model_id}: {u.calls} call(s), {u.input_tokens} in / {u.output_tokens} out "
            f"tokens, {u.seconds:.1f}s, ≈{cost}"
        )
    timings = ", ".join(f"{k} {v:.1f}s" for k, v in report.timings_s.items())
    lines.append(f"timings: {timings}")
    for err in report.errors:
        lines.append(f"error: {err}")
    return "\n".join(lines)
