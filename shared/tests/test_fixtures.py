"""Every fixture must validate against the frozen schemas and agree with the shared helpers."""

import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from shared.corridor import SEGMENT_BY_ID, match_segments
from shared.schemas import (
    AgentPayload,
    Decision,
    Draft,
    RoadSignal,
    Trip,
    TripDay,
    WeatherSnapshot,
    band_for,
    feed_item_id,
)

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"

SCHEMA_FOR = {
    "trip.json": TypeAdapter(Trip),
    "trip_days.json": TypeAdapter(list[TripDay]),
    "new_items.json": TypeAdapter(AgentPayload),
    "signals.json": TypeAdapter(list[RoadSignal]),
    "weather.json": TypeAdapter(list[WeatherSnapshot]),
    "decision.json": TypeAdapter(Decision),
    "draft.json": TypeAdapter(Draft),
}


def load(name: str):
    raw = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return SCHEMA_FOR[name].validate_python(raw)


def test_every_fixture_has_a_schema():
    assert {p.name for p in FIXTURES.glob("*.json")} == set(SCHEMA_FOR)


@pytest.mark.parametrize("name", sorted(SCHEMA_FOR))
def test_fixture_validates(name):
    load(name)


def test_trip_days_fall_inside_trip():
    trip: Trip = load("trip.json")
    days: list[TripDay] = load("trip_days.json")
    assert {d.trip_id for d in days} == {trip.trip_id}
    assert [d.date for d in days] == [date(2026, 12, d) for d in (26, 27, 28, 29)]


def test_new_items_are_consistent_with_helpers():
    payload: AgentPayload = load("new_items.json")
    assert len(payload.new_items) == 3
    for item in payload.new_items:
        assert item.item_id == feed_item_id(item.url, item.title, item.published)
        assert item.matched_segments == match_segments(f"{item.title} {item.summary or ''}")
    assert [bool(i.matched_segments) for i in payload.new_items] == [True, True, False]


def test_new_items_payload_defaults():
    payload: AgentPayload = load("new_items.json")
    assert payload.weather == [] and payload.trigger == "news"


def test_weather_covers_every_segment_once():
    weather: list[WeatherSnapshot] = load("weather.json")
    assert sorted(w.segment_id for w in weather) == sorted(SEGMENT_BY_ID)
    heavy = {w.segment_id for w in weather if w.snowfall_cm_next_12h >= 5}
    assert heavy == {"SOL-ATS", "ATN-SIS"}
    assert all(w.snowfall_cm_next_24h >= w.snowfall_cm_next_12h for w in weather)


def test_decision_bands_match_band_for():
    decision: Decision = load("decision.json")
    assert decision.bands == {s: band_for(r) for s, r in decision.segment_risks.items()}
    assert decision.bands["ATN-SIS"] == "red"
    assert decision.bands["SOL-ATS"] == "amber"
    others = set(decision.bands) - {"ATN-SIS", "SOL-ATS"}
    assert others and all(decision.bands[s] == "green" for s in others)


def test_decision_covers_every_trip_segment():
    decision: Decision = load("decision.json")
    days: list[TripDay] = load("trip_days.json")
    assert set(decision.segment_risks) == {s for d in days for s in d.segment_ids}
