"""Store contract tests: every behaviour runs against LocalStore (tmp_path) and DynamoStore
(in-memory fake table). DynamoDB key shapes and types are checked separately."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from shared import keys
from shared.schemas import (
    Decision,
    Draft,
    RoadSignal,
    RunRecord,
    Trip,
    TripDay,
    WeatherSnapshot,
)
from shared.store import DynamoStore, LocalStore, shift_to_today, signal_hash

NOW = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)
TRIP = Trip(
    trip_id="t1",
    vehicle="2wd",
    start_date=date(2026, 12, 20),
    end_date=date(2026, 12, 21),
    label="test trip",
)
DAYS = [
    TripDay(trip_id="t1", date=date(2026, 12, 21), segment_ids=["ATN-SIS"], activity="b"),
    TripDay(trip_id="t1", date=date(2026, 12, 20), segment_ids=["DEL-CHD"], activity="a"),
]


def signal(segs: list[str], status: str = "closed", hours_ago: float = 1.0) -> RoadSignal:
    return RoadSignal(
        segment_ids=segs,
        status=status,
        reported_at=NOW - timedelta(hours=hours_ago),
        fetched_at=NOW,
        source="test",
        source_type="news",
        evidence=f"{status} on {'/'.join(segs)}",
        confidence=0.8,
    )


def snapshot(seg: str, minutes_ago: int, snow: float) -> WeatherSnapshot:
    return WeatherSnapshot(
        segment_id=seg,
        fetched_at=NOW - timedelta(minutes=minutes_ago),
        snowfall_cm_next_12h=snow,
        snowfall_cm_next_24h=snow * 1.5,
        min_temp_c_next_12h=-4.5,
    )


def decision(minutes_ago: int, band: str = "red") -> Decision:
    return Decision(
        trip_id="t1",
        at=NOW - timedelta(minutes=minutes_ago),
        segment_risks={"ATN-SIS": 0.71},
        bands={"ATN-SIS": band},
        changed=True,
        alert_text="careful",
        why=["ATN-SIS: closed"],
    )


def put_trip(table, trip: Trip, days: list[TripDay]) -> None:
    table.put_item(
        Item={"PK": f"TRIP#{trip.trip_id}", "SK": "META", **trip.model_dump(mode="json")}
    )
    for d in days:
        table.put_item(
            Item={"PK": f"TRIP#{d.trip_id}", "SK": f"DAY#{d.date}", **d.model_dump(mode="json")}
        )


@pytest.fixture(params=["local", "dynamo"])
def store(request, tmp_path, table):
    if request.param == "local":
        return LocalStore(tmp_path, trips=[TRIP], days=DAYS)
    put_trip(table, TRIP, DAYS)
    return DynamoStore(table)


# --- contract (both backends) ------------------------------------------------------------------


def test_trip_and_days(store):
    assert store.get_trip("t1") == TRIP
    assert store.get_trip("nope") is None
    assert [d.date for d in store.get_trip_days("t1")] == [date(2026, 12, 20), date(2026, 12, 21)]
    assert store.list_active_trips(NOW) == [TRIP]
    assert store.list_active_trips(datetime(2026, 12, 22, 12, tzinfo=UTC)) == []
    ((trip, days),) = store.active_trips(NOW)
    assert trip == TRIP and len(days) == 2


def test_signals_round_trip_dedupe_and_since(store):
    both = signal(["SOL-ATS", "ATN-SIS"])
    old = signal(["ATN-SIS"], status="one_way", hours_ago=30)
    assert store.put_signals([both, old]) == 2
    assert store.put_signals([both]) == 1  # re-saving the same claim overwrites it

    found = store.signals_for_segments(["ATN-SIS", "SOL-ATS"], since=NOW - timedelta(hours=48))
    assert found == [old, both]  # oldest first, each signal once even if stored per segment
    recent = store.signals_for_segments(["ATN-SIS"], since=NOW - timedelta(hours=24))
    assert recent == [both]
    assert store.signals_for_segments(["DEL-CHD"], since=NOW - timedelta(hours=48)) == []


def test_latest_weather_is_newest_per_segment(store):
    store.save_weather([snapshot("ATN-SIS", 60, 2.0), snapshot("SOL-ATS", 60, 1.0)])
    store.save_weather([snapshot("ATN-SIS", 5, 9.5)])
    store.save_weather([snapshot("ATN-SIS", 90, 0.5)])  # late, older snapshot doesn't win
    latest = store.latest_weather(["ATN-SIS", "SOL-ATS", "DEL-CHD"])
    assert set(latest) == {"ATN-SIS", "SOL-ATS"}
    assert latest["ATN-SIS"].snowfall_cm_next_12h == 9.5
    assert isinstance(latest["ATN-SIS"].min_temp_c_next_12h, float)


def test_decisions_latest_wins(store):
    assert store.latest_decision("t1") is None
    store.put_decision(decision(30, "amber"))
    store.put_decision(decision(1, "red"))
    store.put_decision(decision(60, "green"))
    latest = store.latest_decision("t1")
    assert latest is not None and latest.bands == {"ATN-SIS": "red"}
    assert latest.segment_risks == {"ATN-SIS": 0.71}


def test_drafts_round_trip(store):
    draft = Draft(
        draft_id="abc123",
        trip_id="t1",
        to="hotel@example.com",
        subject="s",
        body="b",
        status="PENDING",
        created_at=NOW,
    )
    store.put_draft(draft)
    assert store.get_draft("t1", "abc123") == draft
    assert store.get_draft("t1", "missing") is None


def draft(draft_id: str, minutes_ago: int, status: str = "PENDING", trip_id: str = "t1"):
    return Draft(
        draft_id=draft_id,
        trip_id=trip_id,
        to="hotel@example.com",
        subject="s",
        body="b",
        status=status,
        created_at=NOW - timedelta(minutes=minutes_ago),
    )


def test_put_trip_replaces_days_and_round_trips(store):
    store.put_trip(TRIP, DAYS)
    assert store.get_trip("t1") == TRIP
    assert [d.date for d in store.get_trip_days("t1")] == [date(2026, 12, 20), date(2026, 12, 21)]

    moved = TRIP.model_copy(update={"hotel_email": "h@example.org", "end_date": date(2026, 12, 22)})
    new_days = [d.model_copy(update={"date": d.date + timedelta(days=1)}) for d in DAYS]
    store.put_trip(moved, new_days)  # re-seeding with shifted dates leaves no stale days
    assert store.get_trip("t1").hotel_email == "h@example.org"
    assert [d.date for d in store.get_trip_days("t1")] == [date(2026, 12, 21), date(2026, 12, 22)]


def test_local_put_trip_survives_reload(tmp_path):
    LocalStore(tmp_path, trips=[], days=[]).put_trip(TRIP, DAYS)
    assert LocalStore(tmp_path, trips=[], days=[]).get_trip("t1") == TRIP


def test_list_decisions_newest_first_with_limit(store):
    for minutes in (30, 10, 20):
        store.put_decision(decision(minutes))
    assert [d.at for d in store.list_decisions("t1")] == [
        NOW - timedelta(minutes=m) for m in (10, 20, 30)
    ]
    assert len(store.list_decisions("t1", limit=2)) == 2
    assert store.list_decisions("other") == []


def run_record(minutes_ago: int) -> RunRecord:
    return RunRecord(
        trip_id="t1",
        at=NOW - timedelta(minutes=minutes_ago),
        trigger="replay",
        items_in=4,
        items_kept=3,
        items_rejected=[{"title": "Best time to visit Manali", "reason": "travel guide"}],
        articles_opened=1,
        signals_saved=3,
        bands={"ATN-SIS": "red"},
        changed=True,
        alerted=True,
        models=["us.amazon.nova-2-lite-v1:0"],
        tokens={"input": 1200, "output": 300},
        duration_ms=23000,
    )


def test_list_runs_newest_first_with_limit(store):
    for minutes in (30, 10, 20):
        store.put_run(run_record(minutes))
    runs = store.list_runs("t1")
    assert [r.at for r in runs] == [NOW - timedelta(minutes=m) for m in (10, 20, 30)]
    assert runs[0] == run_record(10)
    assert len(store.list_runs("t1", limit=2)) == 2
    assert store.list_runs("other") == []


def test_run_record_limits():
    with pytest.raises(ValueError):
        RunRecord(
            **{**run_record(0).model_dump(), "items_rejected": [{"title": "x" * 81, "reason": "r"}]}
        )


def test_dynamo_run_item_has_key_and_seven_day_ttl(table):
    DynamoStore(table).put_run(run_record(0))
    (item,) = table.items.values()
    assert item["PK"] == "TRIP#t1" and item["SK"] == "RUN#2026-12-19T10:00:00Z"
    assert item["ttl"] == keys.ttl_in(7, now=NOW)


def test_list_and_find_drafts(store):
    store.put_draft(draft("aaa", 30))
    store.put_draft(draft("bbb", 10))
    store.put_draft(draft("ccc", 5, trip_id="t2"))
    assert [d.draft_id for d in store.list_drafts("t1")] == ["bbb", "aaa"]
    assert store.find_draft("ccc").trip_id == "t2"
    assert store.find_draft("nope") is None


def test_set_draft_status_is_conditional(store):
    store.put_draft(draft("aaa", 5))
    pending = store.get_draft("t1", "aaa")
    assert store.set_draft_status(pending, "SENT", expect="PENDING") is True
    assert store.get_draft("t1", "aaa").status == "SENT"
    assert store.set_draft_status(pending, "SENT", expect="PENDING") is False  # second approve
    assert store.set_draft_status(pending, "IGNORED", expect="PENDING") is False
    assert store.get_draft("t1", "aaa").status == "SENT"
    assert store.set_draft_status(draft("zzz", 1), "SENT", expect="PENDING") is False  # missing


def test_seen_and_weather_triggers(store):
    assert not store.seen("abc")
    store.mark_seen("abc", NOW)
    assert store.seen("abc")
    assert store.last_weather_trigger("t1", "SOL-ATS") is None
    store.mark_weather_trigger("t1", "SOL-ATS", NOW)
    assert store.last_weather_trigger("t1", "SOL-ATS") == NOW


# --- LocalStore specifics ----------------------------------------------------------------------


def test_local_state_persists_and_old_files_load(tmp_path):
    (tmp_path / "state.json").write_text(json.dumps({"seen": {"x": NOW.isoformat()}}))
    store = LocalStore(tmp_path, trips=[TRIP], days=DAYS)  # file from before the agent sections
    assert store.seen("x")
    store.put_signals([signal(["ATN-SIS"])])
    store.put_decision(decision(1))
    again = LocalStore(tmp_path, trips=[TRIP], days=DAYS)
    assert again.latest_decision("t1") is not None
    assert len(again.signals_for_segments(["ATN-SIS"], NOW - timedelta(days=1))) == 1


def test_local_save_raw(tmp_path):
    LocalStore(tmp_path).save_raw("raw/news/20261219T100000Z-x.xml", "<rss/>")
    assert (tmp_path / "raw/news/20261219T100000Z-x.xml").read_text() == "<rss/>"


def test_demo_dates_shift_fixture_trip_to_today(tmp_path):
    store = LocalStore(tmp_path, demo_dates=True, today=date(2026, 12, 19))
    (trip,) = store.trips
    assert (trip.start_date, trip.end_date) == (date(2026, 12, 19), date(2026, 12, 22))
    days = store.get_trip_days(trip.trip_id)
    assert [d.date for d in days] == [date(2026, 12, 19) + timedelta(days=i) for i in range(4)]
    assert days[1].segment_ids == ["MNL-SOL", "SOL-ATS", "ATN-SIS"]  # day 2 is still Sissu day


def test_shift_to_today_keeps_offsets():
    trips, days = shift_to_today([TRIP], DAYS, date(2027, 1, 1))
    assert (trips[0].start_date, trips[0].end_date) == (date(2027, 1, 1), date(2027, 1, 2))
    assert sorted(d.date for d in days) == [date(2027, 1, 1), date(2027, 1, 2)]


def test_signal_hash_ignores_fetched_at():
    a = signal(["ATN-SIS"])
    b = a.model_copy(update={"fetched_at": NOW + timedelta(hours=1)})
    assert signal_hash(a) == signal_hash(b)
    assert signal_hash(a) != signal_hash(signal(["ATN-SIS"], status="open"))


# --- DynamoStore key shapes and types ----------------------------------------------------------


def test_dynamo_key_shapes_and_types(table):
    store = DynamoStore(table)
    store.save_weather([snapshot("ATN-SIS", 0, 12.5)])
    item = table.items[("SEG#ATN-SIS", "WX#2026-12-19T10:00:00Z")]
    assert item["snowfall_cm_next_12h"] == Decimal("12.5")
    assert item["ttl"] == int((NOW + timedelta(days=3)).timestamp())
    assert not any(isinstance(v, float) for v in item.values())

    store.mark_seen("abc", NOW)
    assert ("SEEN#abc", "META") in table.items
    store.mark_weather_trigger("t1", "SOL-ATS", NOW)
    assert ("TRIP#t1", "WXTRIG#SOL-ATS") in table.items

    sig = signal(["SOL-ATS", "ATN-SIS"])
    store.put_signals([sig])
    sk = f"SIG#2026-12-19T09:00:00Z#{signal_hash(sig)}"
    assert {("SEG#SOL-ATS", sk), ("SEG#ATN-SIS", sk)} <= set(table.items)
    assert table.items[("SEG#ATN-SIS", sk)]["ttl"] == int((NOW + timedelta(days=3)).timestamp())

    store.put_decision(decision(0))
    assert table.items[("TRIP#t1", "DECISION#2026-12-19T10:00:00Z")]["segment_risks"] == {
        "ATN-SIS": Decimal("0.71")
    }


def test_dynamo_active_trips_skip_ended_and_other_items(table):
    for trip_id, end in (("live", date(2026, 12, 21)), ("over", date(2026, 12, 1))):
        trip = Trip(
            trip_id=trip_id, vehicle="4x4", start_date=date(2026, 11, 28), end_date=end, label="x"
        )
        day = TripDay(
            trip_id=trip_id, date=date(2026, 12, 20), segment_ids=["DEL-CHD"], activity="x"
        )
        put_trip(table, trip, [day])
    table.put_item(Item={"PK": "SEEN#zzz", "SK": "META", "ttl": 1})

    trips = DynamoStore(table).active_trips(NOW)
    assert [(t.trip_id, [d.trip_id for d in days]) for t, days in trips] == [("live", ["live"])]


class FakeS3:
    def __init__(self) -> None:
        self.puts: list[dict] = []

    def put_object(self, **kwargs) -> None:
        self.puts.append(kwargs)


def test_dynamo_save_raw(table):
    DynamoStore(table).save_raw("raw/sachet/x.xml", "<a/>")  # no bucket: silently skipped
    s3 = FakeS3()
    DynamoStore(table, s3, "bucket").save_raw("raw/openmeteo/x.json", "{}")
    (put,) = s3.puts
    assert (put["Key"], put["ContentType"], put["Body"]) == (
        "raw/openmeteo/x.json",
        "application/json",
        b"{}",
    )
