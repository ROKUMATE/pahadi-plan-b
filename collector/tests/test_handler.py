"""Offline tests for the collector tick: samples + LocalStore in tmp_path, no network/AWS."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest

import collector.handler as h
from shared.corridor import IST, SEGMENTS
from shared.schemas import AgentPayload, Trip, TripDay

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


def test_cli_invoke_local_runs_agent_in_process(tmp_path, monkeypatch, capsys):
    from agent import pipeline

    seen = []

    def fake_extract(item, now, use_browser):
        seen.append((item.feed, use_browser))
        result = pipeline.ExtractionResult(is_road_status_report=False, reason="test")
        return result, pipeline.Usage("fake")

    monkeypatch.setattr(h, "LOCAL_DIR", tmp_path)
    monkeypatch.setattr(pipeline, "extract_item", fake_extract)
    assert h.main(["--local", "--offline", "--invoke-local", "--notify", "print"]) == 0
    out = capsys.readouterr().out
    assert "Agent run for fam-manali-dec26 (trigger=news)" in out
    assert seen and all(browse is False for _, browse in seen)
    state = json.loads((tmp_path / "offline" / "state.json").read_text())
    assert "fam-manali-dec26" in state["decisions"]  # the agent wrote to the collector's store
    assert state["seen"]  # and the collector marked the items seen after a successful run


def test_cli_requires_local():
    with pytest.raises(SystemExit):
        h.main([])


# --- Lambda handler: replay mode ----------------------------------------------------------------


def test_handler_replay_mode_invokes_agent_with_shifted_items(tmp_path, monkeypatch):
    store = make_store(tmp_path, date(2026, 12, 19))
    invoker = Recorder()
    monkeypatch.setattr(h.DynamoStore, "from_env", classmethod(lambda cls: store))
    monkeypatch.setattr(h, "AgentCoreInvoker", lambda: invoker)
    monkeypatch.setattr(h, "run_tick", lambda *a: pytest.fail("a replay must not run a tick"))
    trip_id = store.trips[0].trip_id

    result = h.handler({"mode": "replay", "trip_id": trip_id}, None)
    assert result == {"mode": "replay", "trip_id": trip_id, "items": 4}
    (payload,) = invoker.payloads
    assert payload.trigger == "replay" and payload.replay and payload.trip_id == trip_id
    newest = max(i.published for i in payload.new_items)
    assert datetime.now(UTC) - newest < timedelta(minutes=6)
    assert store.state["seen"] == {}


def test_handler_replay_unknown_trip(tmp_path, monkeypatch):
    store = make_store(tmp_path, date(2026, 12, 19))
    invoker = Recorder()
    monkeypatch.setattr(h.DynamoStore, "from_env", classmethod(lambda cls: store))
    monkeypatch.setattr(h, "AgentCoreInvoker", lambda: invoker)
    result = h.handler({"mode": "replay", "trip_id": "nope"}, None)
    assert result["error"] == "unknown trip" and invoker.payloads == []


def test_handler_schedule_event_runs_a_tick(monkeypatch):
    calls = []
    monkeypatch.setattr(h.DynamoStore, "from_env", classmethod(lambda cls: "store"))
    monkeypatch.setattr(h, "AgentCoreInvoker", lambda: "invoker")
    monkeypatch.setattr(h, "run_tick", lambda now, store, invoker: calls.append((store, invoker)))
    h.handler({}, None)
    assert calls == [("store", "invoker")]


def test_agentcore_client_waits_and_never_retries(monkeypatch):
    monkeypatch.delenv("AWS_PROFILE", raising=False)  # a developer's profile must not be needed
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "x")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "y")
    client = h.AgentCoreInvoker().client
    assert client.meta.config.read_timeout == h.INVOKE_READ_TIMEOUT_S
    assert client.meta.config.retries["total_max_attempts"] == 1


# --- AgentCoreInvoker with fakes -------------------------------------------------------------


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
