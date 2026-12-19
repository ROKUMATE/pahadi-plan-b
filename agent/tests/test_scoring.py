import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from agent.scoring import (
    assess_trip,
    segment_risk,
    signal_risk,
    upcoming_segments,
    weather_risk,
)
from shared.schemas import Decision, RoadSignal, Trip, TripDay, WeatherSnapshot

FIXTURES = Path(__file__).resolve().parents[2] / "shared" / "fixtures"
NOW = datetime.fromisoformat("2026-12-26T17:10:00+05:30")


def load(name: str, model):
    raw = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return TypeAdapter(model).validate_python(raw)


def sig(status="closed", hours_ago=0.0, source_type="police", confidence=1.0, seg="ATN-SIS"):
    at = NOW - timedelta(hours=hours_ago)
    return RoadSignal(
        segment_ids=[seg],
        status=status,
        reported_at=at,
        fetched_at=max(at, NOW),
        source="test",
        source_type=source_type,
        evidence="test",
        confidence=confidence,
    )


def wx(snow=0.0, temp=0.0, vis=None, seg="ATN-SIS"):
    return WeatherSnapshot(
        segment_id=seg,
        fetched_at=NOW,
        snowfall_cm_next_12h=snow,
        snowfall_cm_next_24h=snow,
        min_temp_c_next_12h=temp,
        min_visibility_m_next_12h=vis,
    )


@pytest.fixture
def trip_bundle():
    return (
        load("trip.json", Trip),
        load("trip_days.json", list[TripDay]),
        load("signals.json", list[RoadSignal]),
        load("weather.json", list[WeatherSnapshot]),
    )


# --- signal_risk -----------------------------------------------------------------------------


def test_decay_halves_every_six_hours():
    fresh = signal_risk(sig(hours_ago=0), NOW, "2wd")
    assert fresh == pytest.approx(1.0)
    assert signal_risk(sig(hours_ago=6), NOW, "2wd") == pytest.approx(fresh / 2)
    assert signal_risk(sig(hours_ago=12), NOW, "2wd") == pytest.approx(fresh / 4)


def test_future_dated_report_counts_as_new():
    assert signal_risk(sig(hours_ago=-3), NOW, "2wd") == pytest.approx(1.0)


def test_weight_trust_confidence_multiply():
    risk = signal_risk(sig("one_way", source_type="news", confidence=0.5), NOW, "2wd")
    assert risk == pytest.approx(0.4 * 0.6 * 0.5)


def test_restricted_4x4_exemption():
    restricted = sig("restricted_4x4")
    assert signal_risk(restricted, NOW, "2wd") == pytest.approx(0.8)
    assert signal_risk(restricted, NOW, "4x4") == pytest.approx(0.1)
    assert signal_risk(sig("closed"), NOW, "4x4") == pytest.approx(1.0)  # closed is closed


# --- weather_risk ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("snapshot", "expected"),
    [
        (None, 0.0),
        (wx(snow=0, temp=-10), 0.0),  # cold but dry: no black-ice bump
        (wx(snow=10, temp=0), 0.5),
        (wx(snow=10, temp=-5), 0.7),  # black ice
        (wx(snow=10, temp=0, vis=150), 0.6),  # low visibility
        (wx(snow=0, temp=5, vis=100), 0.1),
        (wx(snow=40, temp=-10, vis=50), 1.0),  # capped
    ],
)
def test_weather_risk(snapshot, expected):
    assert weather_risk(snapshot) == pytest.approx(expected)


# --- segment_risk ----------------------------------------------------------------------------


def test_combined_formula_and_rounding():
    # reports 0.5 (closed, police, conf 0.5) and weather 0.5 → 1 - 0.5 * (1 - 0.3) = 0.65
    assert segment_risk([sig(confidence=0.5)], wx(snow=10), NOW, "2wd") == 0.65
    assert segment_risk([], None, NOW, "2wd") == 0.0


def test_reports_take_the_max_signal():
    signals = [sig("one_way"), sig("closed", confidence=0.9)]
    assert segment_risk(signals, None, NOW, "2wd") == 0.9


def test_newer_open_cancels_older_closed():
    closed = sig("closed", hours_ago=3)
    base = segment_risk([closed], None, NOW, "2wd")
    assert segment_risk([closed, sig("open", hours_ago=1)], None, NOW, "2wd") == round(
        base * 0.3, 2
    )
    # An OLDER open report does not cancel newer bad news.
    assert segment_risk([closed, sig("open", hours_ago=5)], None, NOW, "2wd") == base


def test_heavy_snow_alone_is_amber_or_red():
    assert segment_risk([], wx(snow=12, temp=0), NOW, "2wd") >= 0.3  # amber
    assert segment_risk([], wx(snow=20, temp=-5, vis=100), NOW, "2wd") >= 0.6  # red


# --- assess_trip -----------------------------------------------------------------------------


def test_fixtures_reproduce_decision_json(trip_bundle):
    trip, days, signals, weather = trip_bundle
    expected = load("decision.json", Decision)
    decision = assess_trip(trip, days, signals, weather, expected.at, previous=None)
    assert decision.segment_risks == expected.segment_risks
    assert decision.bands == expected.bands
    assert decision.why == expected.why
    assert decision.changed is True
    assert decision.bands["ATN-SIS"] == "red"
    assert decision.alert_text is None and decision.plan_b is None


def test_same_bands_as_previous_is_not_a_change(trip_bundle):
    trip, days, signals, weather = trip_bundle
    first = assess_trip(trip, days, signals, weather, NOW)
    again = assess_trip(trip, days, signals, weather, NOW + timedelta(minutes=15), first)
    assert again.bands == first.bands
    assert again.changed is False


def test_flipped_band_is_a_change(trip_bundle):
    trip, days, signals, weather = trip_bundle
    first = assess_trip(trip, days, signals, weather, NOW)
    stale = first.model_copy(update={"bands": {**first.bands, "ATN-SIS": "green"}})
    assert assess_trip(trip, days, signals, weather, NOW, stale).changed is True


def test_first_all_green_run_does_not_alert(trip_bundle):
    trip, days, _, _ = trip_bundle
    decision = assess_trip(trip, days, [], [], NOW, previous=None)
    assert set(decision.bands.values()) == {"green"}
    assert decision.changed is False
    assert decision.why == []


def test_finished_days_are_excluded(trip_bundle):
    trip, days, signals, weather = trip_bundle
    on_28th = datetime.fromisoformat("2026-12-28T09:00:00+05:30")
    segments = upcoming_segments(trip, days, on_28th)
    assert segments == ["DEL-CHD", "CHD-MANDI", "MANDI-KUL", "KUL-MNL", "MNL-SOL"]
    decision = assess_trip(trip, days, signals, weather, on_28th)
    assert "ATN-SIS" not in decision.segment_risks


def test_newest_weather_snapshot_wins(trip_bundle):
    trip, days, _, _ = trip_bundle
    old = wx(snow=30, temp=-10, vis=50)
    new = old.model_copy(update={"fetched_at": NOW + timedelta(hours=1), "snowfall_cm_next_12h": 0})
    decision = assess_trip(trip, days, [], [old, new], NOW + timedelta(hours=1))
    assert decision.bands["ATN-SIS"] == "green"
