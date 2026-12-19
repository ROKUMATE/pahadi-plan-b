"""Collector tick (owner: @B): fetch feeds, dedupe, save weather, decide whether to wake the agent.

Lambda handler string: ``collector.handler.handler`` (DynamoStore + AgentCoreInvoker).
Local runs, from the repo root:

    python -m collector.handler --local             # live feeds, .local/state.json, print payloads
    python -m collector.handler --local --offline   # tests/samples "as of" their capture time
"""

import argparse
import json
import logging
import os
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol, TextIO

from pydantic import BaseModel, TypeAdapter

from collector.feeds import imd, news, openmeteo, sachet
from shared import keys
from shared.corridor import IST, SEGMENTS
from shared.schemas import AgentPayload, FeedItem, Trip, TripDay, WeatherSnapshot

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIR = REPO_ROOT / "collector" / "tests" / "samples"
FIXTURES_DIR = REPO_ROOT / "shared" / "fixtures"
LOCAL_DIR = REPO_ROOT / ".local"

WEATHER_TRIGGER_CM = 5.0  # snowfall in the next 12 h that wakes the agent on its own
WEATHER_LOOKAHEAD = timedelta(hours=48)  # only for trip days this close
WEATHER_COOLDOWN = timedelta(hours=6)  # per (trip, segment)
SEEN_TTL_DAYS = 7
WXTRIG_TTL_DAYS = 1
AGENT_ARN_PARAM = "/ppb/agent-runtime-arn"  # must match infra/core_stack.AGENT_ARN_PARAM


# --- Jobs and fetchers -------------------------------------------------------------------------


@dataclass(frozen=True)
class Job:
    """One raw document per tick: feed name, sample/snapshot key, file extension, query."""

    feed: str
    key: str
    ext: str
    query: str | None = None


JOBS: list[Job] = [
    Job("openmeteo", "openmeteo", "json"),
    Job("sachet", "sachet", "xml"),
    Job("imd", "imd", "xml"),
    *(Job("news", f"news-{news.slug(q)}", "xml", q) for q in news.QUERIES),
]
_ITEM_PARSERS = {"sachet": sachet.parse, "imd": imd.parse, "news": news.parse}
_COUNTERS = {
    "openmeteo": openmeteo.entry_count,
    "sachet": sachet.entry_count,
    "imd": imd.entry_count,
    "news": news.entry_count,
}

Fetcher = Callable[[Job], str]


def live_fetch(job: Job) -> str:
    if job.feed == "news":
        return news.fetch(job.query or "")
    return {"openmeteo": openmeteo.fetch, "sachet": sachet.fetch, "imd": imd.fetch}[job.feed]()


class SampleFetcher:
    """Serves tests/samples/<key>.<ext> instead of the network."""

    def __init__(self, directory: Path = SAMPLES_DIR) -> None:
        self.directory = directory

    def __call__(self, job: Job) -> str:
        return (self.directory / f"{job.key}.{job.ext}").read_text(encoding="utf-8")

    @property
    def captured_at(self) -> datetime:
        manifest = json.loads((self.directory / "manifest.json").read_text(encoding="utf-8"))
        return datetime.fromisoformat(manifest["captured_at"])


def raw_key(job: Job, now: datetime) -> str:
    """raw/<feed>/<utc ts>.<ext>; news has 3 docs per tick, so it gets a -<query> suffix."""
    stamp = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    suffix = f"-{job.key.removeprefix('news-')}" if job.feed == "news" else ""
    return f"raw/{job.feed}/{stamp}{suffix}.{job.ext}"


# --- Stores ------------------------------------------------------------------------------------


class Store(Protocol):
    def seen(self, item_id: str) -> bool: ...
    def mark_seen(self, item_id: str, now: datetime) -> None: ...
    def save_weather(self, snapshots: list[WeatherSnapshot]) -> None: ...
    def save_raw(self, job: Job, body: str, now: datetime) -> None: ...
    def active_trips(self, now: datetime) -> list[tuple[Trip, list[TripDay]]]: ...
    def last_weather_trigger(self, trip_id: str, segment_id: str) -> datetime | None: ...
    def mark_weather_trigger(self, trip_id: str, segment_id: str, at: datetime) -> None: ...


def _not_ended(trip: Trip, now: datetime) -> bool:
    return trip.end_date >= now.astimezone(IST).date()


class LocalStore:
    """JSON-file store for local runs: <root>/state.json and <root>/raw/. Trips default to
    shared/fixtures/trip.json + trip_days.json."""

    def __init__(
        self,
        root: Path = LOCAL_DIR,
        trips: list[Trip] | None = None,
        days: list[TripDay] | None = None,
    ) -> None:
        self.root = root
        self.path = root / "state.json"
        self.trips = trips if trips is not None else [_load_fixture("trip.json", Trip)]
        self.days = days if days is not None else _load_fixture("trip_days.json", list[TripDay])
        empty: dict[str, dict[str, Any]] = {"seen": {}, "weather": {}, "weather_triggers": {}}
        self.state = (
            json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else empty
        )

    def _save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.state, indent=2, sort_keys=True), encoding="utf-8")

    def seen(self, item_id: str) -> bool:
        return item_id in self.state["seen"]

    def mark_seen(self, item_id: str, now: datetime) -> None:
        self.state["seen"][item_id] = now.isoformat()
        self._save()

    def save_weather(self, snapshots: list[WeatherSnapshot]) -> None:
        for wx in snapshots:  # latest snapshot per segment is enough locally
            self.state["weather"][wx.segment_id] = wx.model_dump(mode="json")
        self._save()

    def save_raw(self, job: Job, body: str, now: datetime) -> None:
        path = self.root / raw_key(job, now)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    def active_trips(self, now: datetime) -> list[tuple[Trip, list[TripDay]]]:
        return [
            (trip, [d for d in self.days if d.trip_id == trip.trip_id])
            for trip in self.trips
            if _not_ended(trip, now)
        ]

    def last_weather_trigger(self, trip_id: str, segment_id: str) -> datetime | None:
        value = self.state["weather_triggers"].get(f"{trip_id}|{segment_id}")
        return datetime.fromisoformat(value) if value else None

    def mark_weather_trigger(self, trip_id: str, segment_id: str, at: datetime) -> None:
        self.state["weather_triggers"][f"{trip_id}|{segment_id}"] = at.isoformat()
        self._save()


def _load_fixture(name: str, model: Any) -> Any:
    return TypeAdapter(model).validate_json((FIXTURES_DIR / name).read_bytes())


def _ddb_item(model: BaseModel) -> dict[str, Any]:
    """JSON-mode dump with floats as Decimal (boto3's resource API rejects floats)."""
    return json.loads(model.model_dump_json(), parse_float=Decimal)


def _strip_keys(item: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in item.items() if k not in (keys.PK_ATTR, keys.SK_ATTR, keys.TTL_ATTR)}


class DynamoStore:
    """Single-table store (keys from shared.keys) + raw snapshots to S3."""

    def __init__(self, table: Any, s3: Any = None, bucket: str | None = None) -> None:
        self.table, self.s3, self.bucket = table, s3, bucket

    @classmethod
    def from_env(cls) -> "DynamoStore":
        import boto3

        table = boto3.resource("dynamodb").Table(os.environ[keys.TABLE_NAME_ENV])
        bucket = os.environ.get(keys.BUCKET_ENV)
        return cls(table, boto3.client("s3") if bucket else None, bucket)

    def _get(self, pk: str, sk: str) -> dict[str, Any] | None:
        return self.table.get_item(Key={keys.PK_ATTR: pk, keys.SK_ATTR: sk}).get("Item")

    def seen(self, item_id: str) -> bool:
        return self._get(keys.seen_pk(item_id), keys.meta_sk()) is not None

    def mark_seen(self, item_id: str, now: datetime) -> None:
        self.table.put_item(
            Item={
                keys.PK_ATTR: keys.seen_pk(item_id),
                keys.SK_ATTR: keys.meta_sk(),
                keys.TTL_ATTR: keys.ttl_in(SEEN_TTL_DAYS, now=now),
                "seen_at": now.isoformat(),
            }
        )

    def save_weather(self, snapshots: list[WeatherSnapshot]) -> None:
        with self.table.batch_writer() as batch:
            for wx in snapshots:
                batch.put_item(
                    Item={
                        keys.PK_ATTR: keys.seg_pk(wx.segment_id),
                        keys.SK_ATTR: keys.wx_sk(wx.fetched_at),
                        keys.TTL_ATTR: keys.ttl_in(keys.WX_TTL_DAYS, now=wx.fetched_at),
                        **_ddb_item(wx),
                    }
                )

    def save_raw(self, job: Job, body: str, now: datetime) -> None:
        if self.s3 is None or not self.bucket:
            return
        content_type = "application/json" if job.ext == "json" else "application/xml"
        self.s3.put_object(
            Bucket=self.bucket,
            Key=raw_key(job, now),
            Body=body.encode("utf-8"),
            ContentType=content_type,
        )

    def active_trips(self, now: datetime) -> list[tuple[Trip, list[TripDay]]]:
        from boto3.dynamodb.conditions import Attr, Key

        metas = self._paginate(
            self.table.scan,
            FilterExpression=Attr(keys.SK_ATTR).eq(keys.meta_sk())
            & Attr(keys.PK_ATTR).begins_with(keys.trip_pk("")),
        )
        result = []
        for item in metas:  # filters re-checked in Python: cheap, and keeps fakes simple
            if item[keys.SK_ATTR] != keys.meta_sk() or not item[keys.PK_ATTR].startswith("TRIP#"):
                continue
            trip = Trip.model_validate(_strip_keys(item))
            if not _not_ended(trip, now):
                continue
            day_items = self._paginate(
                self.table.query,
                KeyConditionExpression=Key(keys.PK_ATTR).eq(keys.trip_pk(trip.trip_id))
                & Key(keys.SK_ATTR).begins_with("DAY#"),
            )
            days = [
                TripDay.model_validate(_strip_keys(d))
                for d in day_items
                if d[keys.PK_ATTR] == keys.trip_pk(trip.trip_id)
                and d[keys.SK_ATTR].startswith("DAY#")
            ]
            result.append((trip, sorted(days, key=lambda d: d.date)))
        return result

    @staticmethod
    def _paginate(operation: Callable[..., dict[str, Any]], **kwargs: Any) -> list[dict]:
        items: list[dict] = []
        while True:
            page = operation(**kwargs)
            items.extend(page.get("Items", []))
            if "LastEvaluatedKey" not in page:
                return items
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def last_weather_trigger(self, trip_id: str, segment_id: str) -> datetime | None:
        item = self._get(keys.trip_pk(trip_id), keys.wxtrig_sk(segment_id))
        return datetime.fromisoformat(item["at"]) if item else None

    def mark_weather_trigger(self, trip_id: str, segment_id: str, at: datetime) -> None:
        self.table.put_item(
            Item={
                keys.PK_ATTR: keys.trip_pk(trip_id),
                keys.SK_ATTR: keys.wxtrig_sk(segment_id),
                keys.TTL_ATTR: keys.ttl_in(WXTRIG_TTL_DAYS, now=at),
                "at": at.isoformat(),
            }
        )


# --- Invokers ----------------------------------------------------------------------------------


class Invoker(Protocol):
    def __call__(self, payload: AgentPayload) -> None: ...


class PrintInvoker:
    """Local stand-in for the agent: pretty-prints the payload it would send."""

    def __init__(self, out: TextIO | None = None) -> None:
        self.out = out

    def __call__(self, payload: AgentPayload) -> None:
        out = self.out or sys.stdout
        print(f"--- AgentPayload for {payload.trip_id} (trigger={payload.trigger}) ---", file=out)
        print(payload.model_dump_json(indent=2), file=out)


class AgentCoreInvoker:
    """Invokes the deployed AgentCore runtime (boto3 "bedrock-agentcore" InvokeAgentRuntime).

    The runtime ARN comes from SSM AGENT_ARN_PARAM unless passed in. runtimeSessionId must be
    33-256 chars; we use a fresh one per call so runs never share microVM state.
    """

    def __init__(self, runtime_arn: str | None = None, client: Any = None, ssm: Any = None):
        self._arn, self._client, self._ssm = runtime_arn, client, ssm

    @property
    def runtime_arn(self) -> str:
        if self._arn is None:
            if self._ssm is None:
                import boto3

                self._ssm = boto3.client("ssm")
            self._arn = self._ssm.get_parameter(Name=AGENT_ARN_PARAM)["Parameter"]["Value"]
        return self._arn

    def __call__(self, payload: AgentPayload) -> None:
        if self._client is None:
            import boto3

            self._client = boto3.client("bedrock-agentcore")
        response = self._client.invoke_agent_runtime(
            agentRuntimeArn=self.runtime_arn,
            runtimeSessionId=f"ppb-{payload.trip_id[:180]}-{uuid.uuid4().hex}",
            contentType="application/json",
            accept="application/json",
            payload=payload.model_dump_json().encode("utf-8"),
        )
        body = response["response"].read()
        logger.info(
            "agent %s for %s: status=%s body=%s",
            payload.trigger,
            payload.trip_id,
            response.get("statusCode"),
            body[:500],
        )


# --- The tick ----------------------------------------------------------------------------------


def _segments_between(days: list[TripDay], first: date, last: date | None = None) -> list[str]:
    used = {
        s
        for d in days
        if d.date >= first and (last is None or d.date <= last)
        for s in d.segment_ids
    }
    return [seg["id"] for seg in SEGMENTS if seg["id"] in used]


def run_tick(
    now: datetime, store: Store, invoker: Invoker, fetcher: Fetcher = live_fetch
) -> dict[str, Any]:
    """One collector run. Never raises for a failing feed; returns a JSON-able summary.

    Wakes the agent (one AgentPayload per active trip) when (a) a new item names a segment the
    trip still drives, or (b) a segment driven within the next 48 h has >= 5 cm snow forecast
    in the next 12 h and wasn't weather-triggered for that trip in the last 6 h. Items are
    marked seen, and weather triggers recorded, only after the invokes succeed.
    """
    feeds: dict[str, dict[str, Any]] = {}
    weather: list[WeatherSnapshot] = []
    candidates: dict[str, FeedItem] = {}
    for job in JOBS:
        stats = feeds.setdefault(job.feed, {"fetched": 0, "kept": 0, "new": 0, "errors": []})
        try:  # one broken feed must not stop the tick
            raw = fetcher(job)
        except Exception as exc:
            logger.warning("feed %s: fetch failed: %r", job.key, exc)
            stats["errors"].append(f"{job.key}: {exc!r}"[:300])
            continue
        try:  # keep the raw doc even if parsing fails: that's when it's most useful
            store.save_raw(job, raw, now)
        except Exception:
            logger.exception("feed %s: saving raw snapshot failed", job.key)
        try:
            stats["fetched"] += _COUNTERS[job.feed](raw)
            if job.feed == "openmeteo":
                weather = openmeteo.parse(raw, now)
                stats["kept"] += len(weather)
            else:
                items = _ITEM_PARSERS[job.feed](raw, now)
                stats["kept"] += len(items)
                for item in items:
                    candidates.setdefault(item.item_id, item)  # news queries overlap
        except Exception as exc:
            logger.exception("feed %s: parse failed", job.key)
            stats["errors"].append(f"{job.key}: {exc!r}"[:300])

    new_items = [item for item in candidates.values() if not store.seen(item.item_id)]
    for item in new_items:
        feeds[item.feed]["new"] += 1
    if weather:
        store.save_weather(weather)
    wx_by_seg = {wx.segment_id: wx for wx in weather}

    today = now.astimezone(IST).date()
    horizon = (now + WEATHER_LOOKAHEAD).astimezone(IST).date()
    trips: list[dict[str, Any]] = []
    all_invoked = True
    for trip, days in store.active_trips(now):
        remaining = _segments_between(days, today)
        items = [i for i in new_items if set(i.matched_segments) & set(remaining)]
        snowy = [
            seg
            for seg in _segments_between(days, today, horizon)
            if seg in wx_by_seg and wx_by_seg[seg].snowfall_cm_next_12h >= WEATHER_TRIGGER_CM
        ]
        cooling = [s for s in snowy if _recently_triggered(store, trip.trip_id, s, now)]
        hot = [s for s in snowy if s not in cooling]

        reasons = []
        if items:
            named = {s for i in items for s in i.matched_segments}
            touched = [s for s in remaining if s in named]  # corridor order
            reasons.append(f"{len(items)} new item(s) on {', '.join(touched)}")
        if hot:
            reasons.append(f">= {WEATHER_TRIGGER_CM:g}cm snow next 12h on {', '.join(hot)}")
        record: dict[str, Any] = {"trip_id": trip.trip_id, "wake": bool(reasons), "invoked": False}
        if not reasons:
            why_not = ["no new items on trip segments"]
            why_not.append(
                f"weather already triggered <6h ago on {', '.join(cooling)}"
                if cooling
                else f"no segment within 48h at >= {WEATHER_TRIGGER_CM:g}cm"
            )
            trips.append({**record, "trigger": None, "reason": "; ".join(why_not)})
            continue

        payload = AgentPayload(
            trip_id=trip.trip_id,
            new_items=items,
            weather=[wx_by_seg[s] for s in remaining if s in wx_by_seg],
            trigger="news" if items else "weather",
        )
        record.update(trigger=payload.trigger, reason="; ".join(reasons))
        try:
            invoker(payload)
        except Exception as exc:
            logger.exception("invoking agent for %s failed", trip.trip_id)
            all_invoked = False
            trips.append({**record, "error": repr(exc)[:300]})
            continue
        for seg in hot:
            store.mark_weather_trigger(trip.trip_id, seg, now)
        trips.append({**record, "invoked": True})

    if all_invoked:  # otherwise leave them unseen so the next tick retries
        for item in new_items:
            store.mark_seen(item.item_id, now)

    return {
        "at": now.isoformat(),
        "feeds": feeds,
        "weather": [wx.model_dump(mode="json") for wx in weather],
        "new_items": [
            {"feed": i.feed, "title": i.title, "segments": i.matched_segments} for i in new_items
        ],
        "trips": trips,
    }


def _recently_triggered(store: Store, trip_id: str, seg: str, now: datetime) -> bool:
    last = store.last_weather_trigger(trip_id, seg)
    return last is not None and now - last < WEATHER_COOLDOWN


# --- Entry points ------------------------------------------------------------------------------


def handler(event: dict, context: object) -> dict[str, Any]:
    """EventBridge-scheduled Lambda entrypoint."""
    logging.getLogger().setLevel(logging.INFO)
    return run_tick(datetime.now(UTC), DynamoStore.from_env(), AgentCoreInvoker())


def format_summary(summary: dict[str, Any], mode: str) -> str:
    at = datetime.fromisoformat(summary["at"]).astimezone(IST)
    lines = [f"Collector tick @ {at:%Y-%m-%d %H:%M} IST ({mode})", ""]
    lines.append(f"{'feed':<10} {'fetched':>7} {'kept':>5} {'new':>4}  error")
    for feed, s in summary["feeds"].items():
        new = "-" if feed == "openmeteo" else str(s["new"])
        error = "; ".join(s["errors"])[:90]
        lines.append(f"{feed:<10} {s['fetched']:>7} {s['kept']:>5} {new:>4}  {error}")
    lines += ["", f"{'segment':<10} {'snow12h':>7} {'snow24h':>7} {'minT':>6} {'minVis':>7}"]
    for wx in summary["weather"]:
        vis = wx["min_visibility_m_next_12h"]
        lines.append(
            f"{wx['segment_id']:<10} {wx['snowfall_cm_next_12h']:>7.1f} "
            f"{wx['snowfall_cm_next_24h']:>7.1f} {wx['min_temp_c_next_12h']:>6.1f} "
            f"{'-' if vis is None else f'{vis:.0f}':>7}"
        )
    if summary["new_items"]:
        lines += ["", "new items:"]
        for item in summary["new_items"]:
            lines.append(f"  [{item['feed']}] {','.join(item['segments'])}: {item['title'][:90]}")
    lines.append("")
    if not summary["trips"]:
        lines.append("would wake agent: no (no active trips)")
    for trip in summary["trips"]:
        verdict = "yes" if trip["wake"] else "no"
        extra = f", invoke failed: {trip['error']}" if trip.get("error") else ""
        lines.append(f"would wake agent: {verdict} ({trip['trip_id']}: {trip['reason']}{extra})")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one collector tick.")
    parser.add_argument("--local", action="store_true", help="LocalStore + PrintInvoker")
    parser.add_argument("--offline", action="store_true", help="use tests/samples, no network")
    parser.add_argument("--reset", action="store_true", help="forget local seen/trigger state")
    args = parser.parse_args(argv)
    if not args.local:
        parser.error("only --local is supported from the CLI (Lambda calls handler())")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    root = LOCAL_DIR / "offline" if args.offline else LOCAL_DIR
    if args.reset and (root / "state.json").exists():
        (root / "state.json").unlink()
    store = LocalStore(root)
    fetcher: Fetcher = live_fetch
    now = datetime.now(UTC)
    if args.offline:
        samples = SampleFetcher()
        fetcher, now = samples, samples.captured_at
    summary = run_tick(now, store, PrintInvoker(), fetcher)
    print(format_summary(summary, "offline samples" if args.offline else "live"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
