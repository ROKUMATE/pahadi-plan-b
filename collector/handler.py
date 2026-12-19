"""Collector tick (owner: @B): fetch feeds, dedupe, save weather, decide whether to wake the agent.

Lambda handler string: ``collector.handler.handler`` (DynamoStore + AgentCoreInvoker).
Local runs, from the repo root:

    python -m collector.handler --local             # live feeds, .local/state.json, print payloads
    python -m collector.handler --local --offline   # tests/samples "as of" their capture time
    python -m collector.handler --local --demo-dates --invoke-local --notify print|telegram
        # the whole loop: collector -> agent pipeline (Bedrock) -> notifier, trip starting today
"""

import argparse
import json
import logging
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol, TextIO

from collector.feeds import imd, news, openmeteo, sachet
from shared import config
from shared.corridor import IST, SEGMENTS
from shared.schemas import AgentPayload, FeedItem, TripDay, WeatherSnapshot
from shared.store import LOCAL_DIR, DynamoStore, LocalStore, Store

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIR = REPO_ROOT / "collector" / "tests" / "samples"

WEATHER_TRIGGER_CM = 5.0  # snowfall in the next 12 h that wakes the agent on its own
WEATHER_LOOKAHEAD = timedelta(hours=48)  # only for trip days this close
WEATHER_COOLDOWN = timedelta(hours=6)  # per (trip, segment)
AGENT_ARN_PARAM = config.AGENT_ARN_PARAM
INVOKE_READ_TIMEOUT_S = 170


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


class LocalInvoker:
    """Runs the agent pipeline in-process against the same store (the local end-to-end loop).

    The agent is imported lazily: the collector Lambda never ships or imports it.
    """

    def __init__(
        self,
        store: Store,
        now: datetime,
        notify: str = "print",
        use_browser: bool = False,
        out: TextIO | None = None,
    ) -> None:
        self.store, self.now, self.notify, self.use_browser = store, now, notify, use_browser
        self.out = out
        self.reports: list[Any] = []

    def __call__(self, payload: AgentPayload) -> None:
        from agent import pipeline
        from agent.notify import make_notifier

        report = pipeline.run(
            payload, self.store, make_notifier(self.notify), self.now, use_browser=self.use_browser
        )
        self.reports.append(report)
        print(pipeline.format_report(report), file=self.out or sys.stdout)
        print(file=self.out or sys.stdout)


class AgentCoreInvoker:
    """Invokes the deployed AgentCore runtime (boto3 "bedrock-agentcore" InvokeAgentRuntime).

    The runtime ARN comes from SSM AGENT_ARN_PARAM unless passed in. runtimeSessionId must be
    33-256 chars; we use a fresh one per call so runs never share microVM state.
    """

    def __init__(self, runtime_arn: str | None = None, client: Any = None, ssm: Any = None):
        self._arn, self._client, self._ssm = runtime_arn, client, ssm

    @property
    def ssm(self) -> Any:
        if self._ssm is None:
            import boto3

            self._ssm = boto3.client("ssm", region_name=config.REGION)
        return self._ssm

    @property
    def client(self) -> Any:
        if self._client is None:
            import boto3
            from botocore.config import Config

            # One agent run can take a minute or more: wait for it (the Lambda has 180 s) and
            # never retry, since a retried invoke would run the agent and alert twice.
            self._client = boto3.client(
                "bedrock-agentcore",
                region_name=config.REGION,
                config=Config(
                    read_timeout=INVOKE_READ_TIMEOUT_S,
                    connect_timeout=10,
                    retries={"total_max_attempts": 1},
                ),
            )
        return self._client

    @property
    def runtime_arn(self) -> str:
        if self._arn is None:
            self._arn = self.ssm.get_parameter(Name=AGENT_ARN_PARAM)["Parameter"]["Value"]
        return self._arn

    def __call__(self, payload: AgentPayload) -> None:
        response = self.client.invoke_agent_runtime(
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
            store.save_raw(raw_key(job, now), raw)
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


def run_replay(trip_id: str, now: datetime, store: Store, invoker: Invoker) -> dict[str, Any]:
    """Send the scripted snow event (replay/items.json, re-dated to the last 20 minutes) to the
    agent for one trip. Nothing is marked seen: a replay can run any number of times."""
    from replay.replay import load_items, shift

    if store.get_trip(trip_id) is None:
        logger.error("replay: unknown trip %r", trip_id)
        return {"mode": "replay", "trip_id": trip_id, "error": "unknown trip"}
    payload = shift(load_items(), now, trip_id)
    invoker(payload)
    return {"mode": "replay", "trip_id": trip_id, "items": len(payload.new_items)}


def handler(event: dict, context: object) -> dict[str, Any]:
    """Lambda entrypoint: EventBridge Scheduler ticks (any event), or
    {"mode": "replay", "trip_id": ...} from the API's POST /replay."""
    logging.getLogger().setLevel(logging.INFO)
    now, store, invoker = datetime.now(UTC), DynamoStore.from_env(), AgentCoreInvoker()
    if isinstance(event, dict) and event.get("mode") == "replay":
        return run_replay(str(event.get("trip_id", "")), now, store, invoker)
    return run_tick(now, store, invoker)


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
    parser.add_argument(
        "--invoke-local", action="store_true", help="run the agent in-process instead of printing"
    )
    parser.add_argument("--notify", choices=["print", "telegram"], default="print")
    parser.add_argument("--demo-dates", action="store_true", help="shift the trip to start today")
    parser.add_argument("--browser", action="store_true", help="agent may read articles")
    args = parser.parse_args(argv)
    if not args.local:
        parser.error("only --local is supported from the CLI (Lambda calls handler())")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    root = LOCAL_DIR / "offline" if args.offline else LOCAL_DIR
    if args.reset and (root / "state.json").exists():
        (root / "state.json").unlink()
    store = LocalStore(root, demo_dates=args.demo_dates)
    fetcher: Fetcher = live_fetch
    now = datetime.now(UTC)
    if args.offline:
        samples = SampleFetcher()
        fetcher, now = samples, samples.captured_at
    invoker: Invoker = (
        LocalInvoker(store, now, args.notify, args.browser) if args.invoke_local else PrintInvoker()
    )
    summary = run_tick(now, store, invoker, fetcher)
    print(format_summary(summary, "offline samples" if args.offline else "live"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
