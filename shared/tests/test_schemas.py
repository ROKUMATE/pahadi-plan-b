from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from shared.schemas import Decision, RoadSignal, Trip, band_for, feed_item_id

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)


def signal(**overrides) -> dict:
    base = {
        "segment_ids": ["ATN-SIS"],
        "status": "closed",
        "reported_at": NOW,
        "fetched_at": NOW,
        "source": "test",
        "source_type": "news",
        "url": None,
        "evidence": "test",
        "confidence": 0.5,
    }
    return base | overrides


@pytest.mark.parametrize(
    ("risk", "band"),
    [(0.0, "green"), (0.29, "green"), (0.3, "amber"), (0.59, "amber"), (0.6, "red"), (1.0, "red")],
)
def test_band_for(risk, band):
    assert band_for(risk) == band


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_confidence_must_be_probability(confidence):
    with pytest.raises(ValidationError):
        RoadSignal(**signal(confidence=confidence))


def test_naive_datetimes_rejected():
    with pytest.raises(ValidationError):
        RoadSignal(**signal(reported_at=datetime(2026, 12, 26, 12, 0)))


def test_unknown_segment_rejected():
    with pytest.raises(ValidationError):
        RoadSignal(**signal(segment_ids=["ATAL-SISSU"]))


def test_extra_fields_rejected():
    with pytest.raises(ValidationError):
        RoadSignal(**signal(severity="high"))


def test_trip_dates_in_order():
    with pytest.raises(ValidationError):
        Trip(
            trip_id="t",
            vehicle="2wd",
            start_date=date(2026, 12, 29),
            end_date=date(2026, 12, 26),
            label="backwards",
        )


def test_decision_bands_and_risks_cover_same_segments():
    with pytest.raises(ValidationError):
        Decision(
            trip_id="t",
            at=NOW,
            segment_risks={"ATN-SIS": 0.8},
            bands={"ATN-SIS": "red", "SOL-ATS": "amber"},
            changed=True,
            why=[],
        )


def test_feed_item_id():
    a = feed_item_id("https://example.com/a", "title", NOW)
    assert len(a) == 40
    assert a == feed_item_id(" https://example.com/a ", "other title", NOW)  # URL wins
    ist = timezone(timedelta(hours=5, minutes=30))
    # Same instant in a different offset → same id.
    assert feed_item_id(None, "title", NOW) == feed_item_id(None, "title", NOW.astimezone(ist))
    with pytest.raises(ValueError):
        feed_item_id(None, "title", datetime(2026, 12, 26))
