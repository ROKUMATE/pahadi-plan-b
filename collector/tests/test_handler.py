"""Offline tests for the collector tick: samples + LocalStore in tmp_path, no network/AWS."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

import collector.handler as h
from shared.corridor import IST, SEGMENTS
from shared.schemas import AgentPayload, Trip, TripDay, WeatherSnapshot

ALL_SEGMENTS = [seg["id"] for seg in SEGMENTS]
NOW = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)
SOLANG = (32.32, 77.15)  # checkpoint shared by MNL-SOL and SOL-ATS
EMPTY_RSS = '<?xml version="1.0"?><rss version="2.0"><channel><title>t</title></channel></rss>'


class Recorder:
    def __init__(self) -> None:
        self.payloads: list[AgentPayload] = []

    def __call__(self, payload: AgentPayload) -> None:
        self.payloads.append(payload)


def failing_invoker(payload: AgentPayload) -> None:
    raise RuntimeError("agent down")


def make_store(tmp_path, today: date, *, day_offset: int = 0, length: int = 3) -> h.LocalStore:
    """A trip driving every segment on each of ``length`` days from today + day_offset."""
    first = today + timedelta(days=day_offset)
    trip = Trip(
        trip_id="t1",
        vehicle="2wd",
        start_date=first,
        end_date=first + timedelta(days=length - 1),
        label="test trip",
    )
    days = [
        TripDay(
            trip_id="t1", date=first + timedelta(days=i), segment_ids=ALL_SEGMENTS, activity="x"
        )
        for i in range(length)
    ]
    return h.LocalStore(tmp_path, trips=[trip], days=days)


def weather_only(forecast_json: str):
    def fetch(job: h.Job) -> str:
        return forecast_json if job.feed == "openmeteo" else EMPTY_RSS

    return fetch


# --- dedupe across ticks -----------------------------------------------------------------------


def test_second_tick_with_same_samples_is_quiet(tmp_path, samples_dir, captured_at):
    store = make_store(tmp_path, captured_at.astimezone(IST).date())
    fetcher, invoker = h.SampleFetcher(samples_dir), Recorder()

    first = h.run_tick(captured_at, store, invoker, fetcher)
    assert first["feeds"]["sachet"] == {"fetched": 100, "kept": 1, "new": 1, "errors": []}
    assert first["feeds"]["news"]["new"] == 1 and first["feeds"]["imd"]["new"] == 0
    assert len(invoker.payloads) == 1
    payload = invoker.payloads[0]
    assert payload.trigger == "news" and len(payload.new_items) == 2
    assert [w.segment_id for w in payload.weather] == ALL_SEGMENTS
    assert first["trips"][0]["invoked"] is True
    assert list((tmp_path / "raw" / "news").glob("*.xml"))  # raw snapshots kept locally

    second = h.run_tick(captured_at + timedelta(minutes=15), store, invoker, fetcher)
    assert sum(f["new"] for f in second["feeds"].values()) == 0
    assert second["new_items"] == []
    assert len(invoker.payloads) == 1  # no second invoke
    assert second["trips"][0]["wake"] is False

    # State survives a fresh LocalStore on the same directory.
    assert h.LocalStore(tmp_path).seen(payload.new_items[0].item_id)


def test_failed_invoke_leaves_items_unseen(tmp_path, samples_dir, captured_at):
    store = make_store(tmp_path, captured_at.astimezone(IST).date())
    fetcher = h.SampleFetcher(samples_dir)
    failed = h.run_tick(captured_at, store, failing_invoker, fetcher)
    assert "agent down" in failed["trips"][0]["error"]

    invoker = Recorder()
    h.run_tick(captured_at + timedelta(minutes=15), store, invoker, fetcher)
    assert len(invoker.payloads) == 1 and len(invoker.payloads[0].new_items) == 2


# --- weather trigger ---------------------------------------------------------------------------


def test_weather_threshold_triggers_once_per_cooldown(tmp_path, forecast):
    store = make_store(tmp_path, NOW.astimezone(IST).date())
    fetcher, invoker = weather_only(forecast(NOW, SOLANG)), Recorder()

    first = h.run_tick(NOW, store, invoker, fetcher)
    assert [p.trigger for p in invoker.payloads] == ["weather"]
    assert invoker.payloads[0].new_items == []
    assert "MNL-SOL, SOL-ATS" in first["trips"][0]["reason"]

    again = h.run_tick(NOW + timedelta(hours=1), store, invoker, fetcher)
    assert len(invoker.payloads) == 1  # not twice
    assert "already triggered" in again["trips"][0]["reason"]

    h.run_tick(NOW + timedelta(hours=7), store, invoker, fetcher)
    assert len(invoker.payloads) == 2  # cooldown over


def test_weather_ignores_days_beyond_48h(tmp_path, forecast):
    store = make_store(tmp_path, NOW.astimezone(IST).date(), day_offset=4)
    invoker = Recorder()
    summary = h.run_tick(NOW, store, invoker, weather_only(forecast(NOW, SOLANG)))
    assert invoker.payloads == []
    assert summary["trips"][0]["wake"] is False


def test_light_snow_does_not_trigger(tmp_path, forecast):
    store = make_store(tmp_path, NOW.astimezone(IST).date())
    invoker = Recorder()
    h.run_tick(NOW, store, invoker, weather_only(forecast(NOW)))  # dry everywhere
    assert invoker.payloads == []


# --- robustness ----------------------------------------------------------------------------------


def test_failing_feed_is_logged_and_skipped(tmp_path, samples_dir, captured_at):
    samples = h.SampleFetcher(samples_dir)

    def flaky(job: h.Job) -> str:
        if job.feed == "sachet":
            raise TimeoutError("sachet timed out")
        return samples(job)

    invoker = Recorder()
    summary = h.run_tick(captured_at, make_store(tmp_path, captured_at.date()), invoker, flaky)
    assert "sachet timed out" in summary["feeds"]["sachet"]["errors"][0]
    assert summary["feeds"]["news"]["new"] == 1
    assert [len(p.new_items) for p in invoker.payloads] == [1]


def test_unparseable_feed_is_logged_and_skipped(tmp_path, samples_dir, captured_at):
    samples = h.SampleFetcher(samples_dir)

    def broken(job: h.Job) -> str:
        return "{not json" if job.feed == "openmeteo" else samples(job)

    summary = h.run_tick(captured_at, make_store(tmp_path, captured_at.date()), Recorder(), broken)
    assert summary["feeds"]["openmeteo"]["errors"] and summary["weather"] == []
    assert (tmp_path / "raw" / "openmeteo").exists()  # raw kept for debugging


def test_ended_trips_are_ignored(tmp_path, samples_dir, captured_at):
    store = make_store(tmp_path, captured_at.date(), day_offset=-5)
    invoker = Recorder()
    summary = h.run_tick(captured_at, store, invoker, h.SampleFetcher(samples_dir))
    assert summary["trips"] == [] and invoker.payloads == []


# --- CLI -----------------------------------------------------------------------------------------


def test_cli_offline(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(h, "LOCAL_DIR", tmp_path)
    assert h.main(["--local", "--offline"]) == 0
    out = capsys.readouterr().out
    assert "trigger=news" in out
    assert "would wake agent: yes (fam-manali-dec26" in out

    h.main(["--local", "--offline"])
    assert "would wake agent: no (fam-manali-dec26" in capsys.readouterr().out

    h.main(["--local", "--offline", "--reset"])
    assert "would wake agent: yes" in capsys.readouterr().out


def test_cli_requires_local():
    with pytest.raises(SystemExit):
        h.main([])


# --- DynamoStore / AgentCoreInvoker with fakes ---------------------------------------------------


class FakeTable:
    """Just enough of a boto3 Table: expressions are ignored (DynamoStore re-filters)."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict] = {}

    def put_item(self, Item: dict) -> None:
        self.items[(Item["PK"], Item["SK"])] = Item

    def get_item(self, Key: dict) -> dict:
        item = self.items.get((Key["PK"], Key["SK"]))
        return {"Item": item} if item else {}

    def batch_writer(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def scan(self, **kwargs) -> dict:
        items = sorted(self.items.values(), key=lambda i: (i["PK"], i["SK"]))
        if "ExclusiveStartKey" not in kwargs:  # two pages, to exercise pagination
            return {"Items": items[:1], "LastEvaluatedKey": {"PK": "x"}}
        return {"Items": items[1:]}

    def query(self, **kwargs) -> dict:
        return {"Items": list(self.items.values())}


def test_dynamo_store_key_shapes_and_types():
    table = FakeTable()
    store = h.DynamoStore(table)
    wx = WeatherSnapshot(
        segment_id="ATN-SIS",
        fetched_at=NOW,
        snowfall_cm_next_12h=12.5,
        snowfall_cm_next_24h=20.0,
        min_temp_c_next_12h=-7.5,
    )
    store.save_weather([wx])
    item = table.items[("SEG#ATN-SIS", "WX#2026-12-19T10:00:00Z")]
    assert item["snowfall_cm_next_12h"] == Decimal("12.5")
    assert item["ttl"] == int((NOW + timedelta(days=3)).timestamp())
    assert not any(isinstance(v, float) for v in item.values())

    assert not store.seen("abc")
    store.mark_seen("abc", NOW)
    assert store.seen("abc") and ("SEEN#abc", "META") in table.items

    assert store.last_weather_trigger("t1", "SOL-ATS") is None
    store.mark_weather_trigger("t1", "SOL-ATS", NOW)
    assert store.last_weather_trigger("t1", "SOL-ATS") == NOW
    assert ("TRIP#t1", "WXTRIG#SOL-ATS") in table.items

    store.save_raw(h.JOBS[0], "{}", NOW)  # no bucket configured: silently skipped


def test_dynamo_store_active_trips():
    table = FakeTable()
    for trip_id, end in (("live", date(2026, 12, 21)), ("over", date(2026, 12, 1))):
        trip = Trip(
            trip_id=trip_id, vehicle="4x4", start_date=date(2026, 11, 28), end_date=end, label="x"
        )
        table.put_item(Item={"PK": f"TRIP#{trip_id}", "SK": "META", **trip.model_dump(mode="json")})
        day = TripDay(
            trip_id=trip_id, date=date(2026, 12, 20), segment_ids=["DEL-CHD"], activity="x"
        )
        table.put_item(
            Item={"PK": f"TRIP#{trip_id}", "SK": "DAY#2026-12-20", **day.model_dump(mode="json")}
        )
    table.put_item(Item={"PK": "SEEN#zzz", "SK": "META", "ttl": 1})

    trips = h.DynamoStore(table).active_trips(NOW)
    assert [(t.trip_id, [d.trip_id for d in days]) for t, days in trips] == [("live", ["live"])]


class FakeAgentCore:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def invoke_agent_runtime(self, **kwargs) -> dict:
        self.calls.append(kwargs)

        class Body:
            def read(self) -> bytes:
                return b'{"status": "todo"}'

        return {"response": Body(), "statusCode": 200}


class FakeSSM:
    def get_parameter(self, Name: str) -> dict:
        assert Name == "/ppb/agent-runtime-arn"
        return {"Parameter": {"Value": "arn:aws:bedrock-agentcore:us-east-1:1:runtime/x"}}


def test_agentcore_invoker_call_shape():
    client = FakeAgentCore()
    invoker = h.AgentCoreInvoker(client=client, ssm=FakeSSM())
    invoker(AgentPayload(trip_id="t1", new_items=[], trigger="manual"))
    (call,) = client.calls
    assert call["agentRuntimeArn"].endswith("runtime/x")
    assert 33 <= len(call["runtimeSessionId"]) <= 256
    assert json.loads(call["payload"])["trigger"] == "manual"
