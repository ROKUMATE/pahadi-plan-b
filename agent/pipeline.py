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

from agent.places import off_corridor_places
from agent.prompts import EXTRACT_BROWSE_HINT, EXTRACT_SYSTEM, PLAN_SYSTEM
from agent.scoring import assess_trip, upcoming_segments
from shared import config
from shared.corridor import IST, SEGMENT_BY_ID, SEGMENTS
from shared.schemas import (
    AgentPayload,
    Decision,
    Draft,
    FeedItem,
    RoadSignal,
    SignalStatus,
    SourceType,
    Trip,
    TripDay,
)
from shared.store import Store

logger = logging.getLogger(__name__)

EXTRACT_MODEL_ID = os.environ.get("EXTRACT_MODEL_ID", "us.amazon.nova-2-lite-v1:0")
PLAN_MODEL_ID = os.environ.get("PLAN_MODEL_ID", "us.amazon.nova-pro-v1:0")

MAX_ITEMS = 10  # extraction calls per run
SIGNAL_LOOKBACK = timedelta(hours=48)
FUTURE_SLACK = timedelta(minutes=10)  # reported_at further ahead than this is not trusted
ALERT_MAX_CHARS = 400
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
    )
    return result.structured_output, usage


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
    missing/odd reported_at, keep evidence to one line. Returns (signals, dropped)."""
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
                confidence=min(1.0, max(0.0, raw.confidence)),
            )
        )
    return kept, dropped


STATUS_WORDS = {
    "closed": "closed",
    "restricted_4x4": "open only to 4x4 vehicles",
    "one_way": "one-way traffic",
    "open": "open",
    "unknown": "hazard warning, road status unknown",
}
MAX_PLAN_EVIDENCE = 8


def _plain_reason(text: str) -> str:
    """'ATN-SIS: restricted_4x4 (police, 1.2h old, conf 0.9)' -> segment name + plain words."""
    seg, _, rest = text.partition(": ")
    for code in ("restricted_4x4", "one_way", "unknown"):
        rest = re.sub(rf"\b{code}\b", STATUS_WORDS[code], rest)
    rest = rest.replace("conf ", "confidence ")
    return f"{SEGMENT_BY_ID[seg]['name'] if seg in SEGMENT_BY_ID else seg}: {rest}"


def plan_context(
    trip: Trip,
    days: list[TripDay],
    decision: Decision,
    now: datetime,
    signals: list[RoadSignal] = (),
) -> dict:
    """What the PLAN step sees: the remaining days with bands and a safe stop, the vehicle, the
    reasons behind the bands and the newest reports on affected segments, all in plain words."""
    today = now.astimezone(IST).date()
    bad = {s for s, band in decision.bands.items() if band != "green"}
    evidence = [
        f"{' / '.join(SEGMENT_BY_ID[x]['name'] for x in sig.segment_ids)}: "
        f"{STATUS_WORDS[sig.status]}. {sig.evidence} ({sig.source}, "
        f"{(now - sig.reported_at).total_seconds() / 3600:.1f} h ago, "
        f"confidence {sig.confidence:g})"
        for sig in sorted(signals, key=lambda x: x.reported_at, reverse=True)
        if bad & set(sig.segment_ids)
    ][:MAX_PLAN_EVIDENCE]
    return {
        "now": now.astimezone(IST).isoformat(timespec="minutes"),
        "trip": {"label": trip.label, "vehicle": trip.vehicle},
        "remaining_days": [_day_context(d, decision) for d in days if d.date >= today],
        "why_bands": [_plain_reason(w) for w in decision.why],
        "reports": evidence,
    }


def _day_context(day: TripDay, decision: Decision) -> dict:
    bad = [s for s in day.segment_ids if decision.bands.get(s, "green") != "green"]
    context = {
        "date": day.date.isoformat(),
        "day": day.date.strftime("%a %d %b"),
        "activity": day.activity,
        "segments": [
            {
                "name": SEGMENT_BY_ID[s]["name"],
                "band": decision.bands.get(s, "green"),
                "risk": decision.segment_risks.get(s, 0.0),
            }
            for s in day.segment_ids
        ],
    }
    if bad:
        context["safe_stop"] = SAFE_STOP[bad[0]]
    return context


def check_plan(plan: AlertPlan) -> list[str]:
    """Problems that make a model-written plan unusable; empty means it's fine."""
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


def fallback_plan(trip: Trip, days: list[TripDay], decision: Decision, now: datetime) -> AlertPlan:
    """Deterministic advisory from decision.why, used when the model's plan fails twice."""
    bad = [s for s in decision.bands if decision.bands[s] != "green"]
    worst = max(bad, key=lambda s: (decision.segment_risks[s], -_SEGMENT_ORDER[s]))
    today = now.astimezone(IST).date()
    day = next((d for d in days if d.date >= today and worst in d.segment_ids), None)
    first_bad = next((s for s in day.segment_ids if s in bad), worst) if day else worst
    when = day.date.strftime("%a %d %b") if day else "Coming days"
    reason = decision.why[0].split(": ", 1)[-1] if decision.why else "risk reported"
    alert = (
        f"{when}, {SEGMENT_BY_ID[worst]['name']}: {decision.bands[worst].upper()} risk. "
        f"Reports: {reason}. Advisory only; follow police instructions."
    )
    names = ", ".join(SEGMENT_BY_ID[s]["name"] for s in sorted(bad, key=_SEGMENT_ORDER.__getitem__))
    plan_b = (
        f"Do not drive {names} until the police or the district administration say it is open. "
        f"Wait in {SAFE_STOP[first_bad]} and check the latest updates before setting out. "
        "Follow all police instructions."
    )
    return AlertPlan(alert_text=_one_line(alert, ALERT_MAX_CHARS), plan_b=plan_b)


def make_plan(
    planner: Planner,
    trip: Trip,
    days: list[TripDay],
    decision: Decision,
    now: datetime,
    report: RunReport,
    signals: list[RoadSignal] = (),
) -> tuple[AlertPlan, PlanSource]:
    """PLAN with a guard: validate, retry once with the problems, then fall back to a template."""
    context = plan_context(trip, days, decision, now, signals)
    feedback: str | None = None
    for source in ("model", "model_retry"):
        try:
            plan, usage = planner(context, feedback)
            _add_usage(report, usage)
        except Exception as exc:
            logger.exception("plan step failed")
            report.errors.append(f"plan ({source}): {exc!r}"[:300])
            feedback = f"- the previous attempt failed: {type(exc).__name__}"
            continue
        problems = check_plan(plan)
        if not problems:
            return plan, source  # type: ignore[return-value]
        report.errors.append(f"plan ({source}) rejected: {'; '.join(problems)}"[:300])
        feedback = "\n".join(f"- {p}" for p in problems)
    return fallback_plan(trip, days, decision, now), "fallback"


def make_draft(trip: Trip, body: str, now: datetime) -> Draft:
    return Draft(
        draft_id=secrets.token_hex(6),  # short: Telegram callback_data is capped at 64 bytes
        trip_id=trip.trip_id,
        to=os.environ.get(HOTEL_EMAIL_ENV) or HOTEL_EMAIL_PLACEHOLDER,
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
    decision = assess_trip(
        trip,
        days,
        recent,
        list(store.latest_weather(upcoming).values()),
        now,
        previous=store.latest_decision(trip.trip_id),
    )

    # PLAN (only when something changed and something is not green)
    draft: Draft | None = None
    needs_alert = decision.changed and any(b != "green" for b in decision.bands.values())
    if needs_alert:
        t = time.perf_counter()
        alert_plan, report.plan_source = make_plan(plan, trip, days, decision, now, report, recent)
        decision = decision.model_copy(
            update={"alert_text": alert_plan.alert_text, "plan_b": alert_plan.plan_b}
        )
        if alert_plan.hotel_request and alert_plan.hotel_request.strip():
            draft = make_draft(trip, alert_plan.hotel_request, now)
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
    return report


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
