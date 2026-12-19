"""Deterministic per-segment risk scoring (owner: @A). Pure functions, no I/O.

    signal risk  = status_weight × source_trust × confidence × 0.5 ** (age_h / 6)
    reports      = max signal risk on the segment (× 0.3 if a newer "open" report exists)
    weather risk = min(1, snow_12h / 20) + 0.2 black-ice bump + 0.1 low-visibility bump, ≤ 1
    segment risk = 1 - (1 - reports) * (1 - 0.6 * weather), rounded to 2 dp

Bands come from shared.schemas.band_for (>=0.6 red, >=0.3 amber, else green).
"""

from datetime import datetime

from shared.corridor import IST, SEGMENTS
from shared.schemas import (
    Decision,
    RoadSignal,
    SignalStatus,
    SourceType,
    Trip,
    TripDay,
    Vehicle,
    WeatherSnapshot,
    band_for,
)

STATUS_WEIGHT: dict[SignalStatus, float] = {
    "closed": 1.0,
    "restricted_4x4": 0.8,
    "one_way": 0.4,
    "open": 0.0,
    "unknown": 0.2,
}
RESTRICTED_4X4_WEIGHT_FOR_4X4 = 0.1  # a 4x4-only restriction barely matters to a 4x4
SOURCE_TRUST: dict[SourceType, float] = {"police": 1.0, "sachet": 0.9, "imd": 0.9, "news": 0.6}
HALF_LIFE_H = 6.0

SNOW_FULL_RISK_CM = 20.0  # 20 cm in 12 h → weather risk 1
BLACK_ICE_BELOW_C = -2.0
BLACK_ICE_BUMP = 0.2
LOW_VISIBILITY_M = 200.0
LOW_VISIBILITY_BUMP = 0.1

WEATHER_FACTOR = 0.6  # weather alone can reach at most 0.6 (just red)
OPEN_DAMPING = 0.3  # a newer "open" report keeps 30% of the older bad news


def _age_h(signal: RoadSignal, now: datetime) -> float:
    """Hours since the SOURCE reported it; future-dated reports count as brand new."""
    return max(0.0, (now - signal.reported_at).total_seconds() / 3600)


def signal_risk(signal: RoadSignal, now: datetime, vehicle: Vehicle) -> float:
    """Risk (0..1) from one RoadSignal, decaying by half every HALF_LIFE_H hours."""
    weight = STATUS_WEIGHT[signal.status]
    if signal.status == "restricted_4x4" and vehicle == "4x4":
        weight = RESTRICTED_4X4_WEIGHT_FOR_4X4
    decay = 0.5 ** (_age_h(signal, now) / HALF_LIFE_H)
    return weight * SOURCE_TRUST[signal.source_type] * signal.confidence * decay


def _black_ice(wx: WeatherSnapshot) -> bool:
    return wx.min_temp_c_next_12h < BLACK_ICE_BELOW_C and wx.snowfall_cm_next_12h > 0


def _low_visibility(wx: WeatherSnapshot) -> bool:
    vis = wx.min_visibility_m_next_12h
    return vis is not None and vis < LOW_VISIBILITY_M


def weather_risk(wx: WeatherSnapshot | None) -> float:
    """Risk (0..1) from the next-12h outlook; 0 when there is no snapshot."""
    if wx is None:
        return 0.0
    risk = min(1.0, wx.snowfall_cm_next_12h / SNOW_FULL_RISK_CM)
    if _black_ice(wx):
        risk += BLACK_ICE_BUMP
    if _low_visibility(wx):
        risk += LOW_VISIBILITY_BUMP
    return min(1.0, risk)


def _open_supersedes(signals: list[RoadSignal]) -> bool:
    """True if the newest "open" report is newer than every non-open report."""
    opens = [s.reported_at for s in signals if s.status == "open"]
    others = [s.reported_at for s in signals if s.status != "open"]
    return bool(opens) and bool(others) and max(opens) > max(others)


def segment_risk(
    signals: list[RoadSignal],
    wx: WeatherSnapshot | None,
    now: datetime,
    vehicle: Vehicle,
) -> float:
    """Combined risk (0..1, 2 dp) for one segment. ``signals`` must already be for it."""
    reports = max((signal_risk(s, now, vehicle) for s in signals), default=0.0)
    if _open_supersedes(signals):
        reports *= OPEN_DAMPING
    combined = 1 - (1 - reports) * (1 - WEATHER_FACTOR * weather_risk(wx))
    return round(combined, 2)


def upcoming_segments(trip: Trip, days: list[TripDay], now: datetime) -> list[str]:
    """Segments the trip still drives (days >= today in IST), in corridor order."""
    today = now.astimezone(IST).date()
    used = {
        seg for d in days if d.trip_id == trip.trip_id and d.date >= today for seg in d.segment_ids
    }
    return [seg["id"] for seg in SEGMENTS if seg["id"] in used]


def _latest_weather(weather: list[WeatherSnapshot]) -> dict[str, WeatherSnapshot]:
    latest: dict[str, WeatherSnapshot] = {}
    for wx in weather:
        current = latest.get(wx.segment_id)
        if current is None or wx.fetched_at > current.fetched_at:
            latest[wx.segment_id] = wx
    return latest


def _explain(
    seg_id: str,
    signals: list[RoadSignal],
    wx: WeatherSnapshot | None,
    now: datetime,
    vehicle: Vehicle,
) -> str:
    """Machine-readable reason, e.g.
    "ATN-SIS: restricted_4x4 (police, 1.2h old, conf 0.9) + 18cm snow next 12h, min -8°C"."""
    parts: list[str] = []
    if signals:
        top = max(signals, key=lambda s: signal_risk(s, now, vehicle))
        if signal_risk(top, now, vehicle) > 0:
            text = (
                f"{top.status} ({top.source_type}, {_age_h(top, now):.1f}h old, "
                f"conf {top.confidence:g})"
            )
            if _open_supersedes(signals):
                text += " damped by newer open report"
            parts.append(text)
    if wx is not None and weather_risk(wx) > 0:
        bits = []
        if wx.snowfall_cm_next_12h > 0:
            bits.append(f"{wx.snowfall_cm_next_12h:g}cm snow next 12h")
        if _black_ice(wx):
            bits.append(f"min {wx.min_temp_c_next_12h:g}°C")
        if _low_visibility(wx):
            bits.append(f"vis {wx.min_visibility_m_next_12h:g}m")
        parts.append(", ".join(bits))
    return f"{seg_id}: {' + '.join(parts) if parts else 'no specific reason'}"


def assess_trip(
    trip: Trip,
    days: list[TripDay],
    signals: list[RoadSignal],
    weather: list[WeatherSnapshot],
    now: datetime,
    previous: Decision | None = None,
) -> Decision:
    """Score every segment the trip still drives and build a Decision.

    ``changed`` is True if any upcoming segment's band differs from ``previous`` (a segment
    missing from ``previous``, or no previous at all, counts as "green", so a first all-green
    run does not alert). ``why`` lists non-green segments, riskiest first. ``alert_text`` and
    ``plan_b`` are left for the LLM.
    """
    latest_wx = _latest_weather(weather)
    risks: dict[str, float] = {}
    why_rows: list[tuple[float, str]] = []
    for seg_id in upcoming_segments(trip, days, now):
        seg_signals = [s for s in signals if seg_id in s.segment_ids]
        wx = latest_wx.get(seg_id)
        risks[seg_id] = segment_risk(seg_signals, wx, now, trip.vehicle)
        if band_for(risks[seg_id]) != "green":
            why_rows.append((risks[seg_id], _explain(seg_id, seg_signals, wx, now, trip.vehicle)))

    bands = {seg_id: band_for(risk) for seg_id, risk in risks.items()}
    previous_bands = previous.bands if previous is not None else {}
    changed = any(band != previous_bands.get(seg_id, "green") for seg_id, band in bands.items())
    return Decision(
        trip_id=trip.trip_id,
        at=now,
        segment_risks=risks,
        bands=bands,
        changed=changed,
        alert_text=None,
        plan_b=None,
        why=[text for _, text in sorted(why_rows, key=lambda row: -row[0])],
    )
