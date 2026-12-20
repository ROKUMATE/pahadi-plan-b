"""Persistence shared by the collector and the agent: the Store protocol and two backends.

* ``LocalStore``: one JSON file (``<root>/state.json``) plus raw docs under ``<root>/raw/``, for
  local runs and tests. Trips come from ``shared/fixtures`` unless passed in; ``demo_dates=True``
  shifts them so day 1 is today in IST (same day offsets), which makes the fixture trip "live".
* ``DynamoStore``: the single table described in ``shared.keys`` plus raw docs in S3.

Model <-> item conversion: models are dumped in JSON mode with floats as ``Decimal`` (boto3's
resource API rejects floats) and loaded back after dropping the PK/SK/ttl attributes.
boto3 is imported lazily so ``shared`` imports without AWS libraries.
"""

import hashlib
import json
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, TypeAdapter

from shared import config, keys
from shared.corridor import IST
from shared.schemas import (
    Decision,
    Draft,
    DraftStatus,
    RoadSignal,
    RunRecord,
    Trip,
    TripDay,
    WeatherSnapshot,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DIR = REPO_ROOT / "shared" / "fixtures"
LOCAL_DIR = REPO_ROOT / ".local"

SEEN_TTL_DAYS = 7
WXTRIG_TTL_DAYS = 1
SIGNAL_TTL_DAYS = 3  # scoring halves a signal's weight every 6 h, so 3 days is plenty


def signal_hash(signal: RoadSignal) -> str:
    """Stable id for a signal (ignores fetched_at), so re-saving the same claim overwrites it."""
    basis = signal.model_dump_json(exclude={"fetched_at"})
    return hashlib.sha1(basis.encode("utf-8"), usedforsecurity=False).hexdigest()


def _not_ended(trip: Trip, now: datetime) -> bool:
    return trip.end_date >= now.astimezone(IST).date()


class Store(Protocol):
    # collector
    def seen(self, item_id: str) -> bool: ...
    def mark_seen(self, item_id: str, now: datetime) -> None: ...
    def save_weather(self, snapshots: list[WeatherSnapshot]) -> None: ...
    def save_raw(self, key: str, body: str) -> None: ...
    def active_trips(self, now: datetime) -> list[tuple[Trip, list[TripDay]]]: ...
    def last_weather_trigger(self, trip_id: str, segment_id: str) -> datetime | None: ...
    def mark_weather_trigger(self, trip_id: str, segment_id: str, at: datetime) -> None: ...

    # agent
    def get_trip(self, trip_id: str) -> Trip | None: ...
    def get_trip_days(self, trip_id: str) -> list[TripDay]: ...
    def list_active_trips(self, now: datetime) -> list[Trip]: ...
    def put_signals(self, signals: list[RoadSignal]) -> int: ...
    def signals_for_segments(
        self, segment_ids: Iterable[str], since: datetime
    ) -> list[RoadSignal]: ...
    def latest_weather(self, segment_ids: Iterable[str]) -> dict[str, WeatherSnapshot]: ...
    def latest_decision(self, trip_id: str) -> Decision | None: ...
    def put_decision(self, decision: Decision) -> None: ...
    def put_draft(self, draft: Draft) -> None: ...
    def put_run(self, run: RunRecord) -> None: ...
    def get_draft(self, trip_id: str, draft_id: str) -> Draft | None: ...

    # api
    def put_trip(self, trip: Trip, days: list[TripDay]) -> None: ...
    def list_decisions(self, trip_id: str, limit: int = 50) -> list[Decision]: ...
    def list_drafts(self, trip_id: str) -> list[Draft]: ...
    def list_runs(self, trip_id: str, limit: int = 50) -> list[RunRecord]: ...
    def find_draft(self, draft_id: str) -> Draft | None: ...
    def set_draft_status(
        self, draft: Draft, status: DraftStatus, *, expect: DraftStatus, reason: str | None = None
    ) -> bool:
        """Atomically move ``draft`` from ``expect`` to ``status`` (with a ``reason`` for FAILED);
        False if it wasn't in ``expect``."""
        ...


# --- Local JSON store --------------------------------------------------------------------------


def _load_fixture(name: str, model: Any) -> Any:
    return TypeAdapter(model).validate_json((FIXTURES_DIR / name).read_bytes())


def shift_to_today(
    trips: list[Trip], days: list[TripDay], today: date
) -> tuple[list[Trip], list[TripDay]]:
    """Move each trip (and its days) so it starts ``today``, keeping the day offsets."""
    deltas = {t.trip_id: today - t.start_date for t in trips}
    shifted_trips = [
        t.model_copy(
            update={
                "start_date": t.start_date + deltas[t.trip_id],
                "end_date": t.end_date + deltas[t.trip_id],
            }
        )
        for t in trips
    ]
    shifted_days = [
        d.model_copy(update={"date": d.date + deltas.get(d.trip_id, timedelta())}) for d in days
    ]
    return shifted_trips, shifted_days


class LocalStore:
    """JSON-file store for local runs: <root>/state.json and <root>/raw/. Trips default to
    shared/fixtures/trip.json + trip_days.json."""

    _SECTIONS = (
        "seen",
        "weather",
        "weather_triggers",
        "signals",
        "decisions",
        "drafts",
        "trips",
        "runs",
    )

    def __init__(
        self,
        root: Path = LOCAL_DIR,
        trips: list[Trip] | None = None,
        days: list[TripDay] | None = None,
        *,
        demo_dates: bool = False,
        today: date | None = None,
    ) -> None:
        self.root = root
        self.path = root / "state.json"
        trips = trips if trips is not None else [_load_fixture("trip.json", Trip)]
        days = days if days is not None else _load_fixture("trip_days.json", list[TripDay])
        if demo_dates:
            trips, days = shift_to_today(trips, days, today or datetime.now(IST).date())
        self.trips, self.days = trips, days
        self.state: dict[str, Any] = (
            json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        )
        for section in self._SECTIONS:  # older state files lack the agent sections
            self.state.setdefault(section, {})
        for stored in self.state["trips"].values():  # trips created through put_trip
            self._replace_trip(
                Trip.model_validate(stored["trip"]),
                [TripDay.model_validate(d) for d in stored["days"]],
            )

    def _replace_trip(self, trip: Trip, days: list[TripDay]) -> None:
        self.trips = [t for t in self.trips if t.trip_id != trip.trip_id] + [trip]
        self.days = [d for d in self.days if d.trip_id != trip.trip_id] + list(days)

    def _save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.state, indent=2, sort_keys=True), encoding="utf-8")

    # collector

    def seen(self, item_id: str) -> bool:
        return item_id in self.state["seen"]

    def mark_seen(self, item_id: str, now: datetime) -> None:
        self.state["seen"][item_id] = now.isoformat()
        self._save()

    def save_weather(self, snapshots: list[WeatherSnapshot]) -> None:
        for wx in snapshots:  # only the newest snapshot per segment is kept locally
            current = self.state["weather"].get(wx.segment_id)
            if current is None or WeatherSnapshot.model_validate(current).fetched_at <= (
                wx.fetched_at
            ):
                self.state["weather"][wx.segment_id] = wx.model_dump(mode="json")
        self._save()

    def save_raw(self, key: str, body: str) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    def active_trips(self, now: datetime) -> list[tuple[Trip, list[TripDay]]]:
        return [(trip, self.get_trip_days(trip.trip_id)) for trip in self.list_active_trips(now)]

    def last_weather_trigger(self, trip_id: str, segment_id: str) -> datetime | None:
        value = self.state["weather_triggers"].get(f"{trip_id}|{segment_id}")
        return datetime.fromisoformat(value) if value else None

    def mark_weather_trigger(self, trip_id: str, segment_id: str, at: datetime) -> None:
        self.state["weather_triggers"][f"{trip_id}|{segment_id}"] = at.isoformat()
        self._save()

    # agent

    def get_trip(self, trip_id: str) -> Trip | None:
        return next((t for t in self.trips if t.trip_id == trip_id), None)

    def get_trip_days(self, trip_id: str) -> list[TripDay]:
        return sorted((d for d in self.days if d.trip_id == trip_id), key=lambda d: d.date)

    def list_active_trips(self, now: datetime) -> list[Trip]:
        return [t for t in self.trips if _not_ended(t, now)]

    def put_signals(self, signals: list[RoadSignal]) -> int:
        for sig in signals:
            self.state["signals"][signal_hash(sig)] = sig.model_dump(mode="json")
        if signals:  # drop what DynamoDB's TTL would have expired
            newest = max(s.fetched_at for s in signals)
            cutoff = newest - timedelta(days=SIGNAL_TTL_DAYS)
            self.state["signals"] = {
                k: v
                for k, v in self.state["signals"].items()
                if datetime.fromisoformat(v["fetched_at"]) >= cutoff
            }
        self._save()
        return len(signals)

    def signals_for_segments(self, segment_ids: Iterable[str], since: datetime) -> list[RoadSignal]:
        wanted = set(segment_ids)
        found = [RoadSignal.model_validate(v) for v in self.state["signals"].values()]
        return sorted(
            (s for s in found if wanted & set(s.segment_ids) and s.reported_at >= since),
            key=lambda s: s.reported_at,
        )

    def latest_weather(self, segment_ids: Iterable[str]) -> dict[str, WeatherSnapshot]:
        return {
            seg: WeatherSnapshot.model_validate(self.state["weather"][seg])
            for seg in segment_ids
            if seg in self.state["weather"]
        }

    def latest_decision(self, trip_id: str) -> Decision | None:
        stored = self.state["decisions"].get(trip_id, {})
        if not stored:
            return None
        return Decision.model_validate(stored[max(stored, key=datetime.fromisoformat)])

    def put_decision(self, decision: Decision) -> None:
        trip_decisions = self.state["decisions"].setdefault(decision.trip_id, {})
        trip_decisions[decision.at.isoformat()] = decision.model_dump(mode="json")
        self._save()

    def put_draft(self, draft: Draft) -> None:
        self.state["drafts"][f"{draft.trip_id}|{draft.draft_id}"] = draft.model_dump(mode="json")
        self._save()

    def put_run(self, run: RunRecord) -> None:
        cutoff = run.at - timedelta(days=keys.RUN_TTL_DAYS)  # what DynamoDB's TTL would expire
        mine = self.state["runs"].setdefault(run.trip_id, {})
        mine[run.at.isoformat()] = run.model_dump(mode="json")
        for at in [a for a in mine if datetime.fromisoformat(a) < cutoff]:
            del mine[at]
        self._save()

    def get_draft(self, trip_id: str, draft_id: str) -> Draft | None:
        value = self.state["drafts"].get(f"{trip_id}|{draft_id}")
        return Draft.model_validate(value) if value else None

    # api

    def put_trip(self, trip: Trip, days: list[TripDay]) -> None:
        self._replace_trip(trip, days)
        self.state["trips"][trip.trip_id] = {
            "trip": trip.model_dump(mode="json"),
            "days": [d.model_dump(mode="json") for d in days],
        }
        self._save()

    def list_decisions(self, trip_id: str, limit: int = 50) -> list[Decision]:
        stored = self.state["decisions"].get(trip_id, {}).values()
        decisions = sorted((Decision.model_validate(v) for v in stored), key=lambda d: d.at)
        return decisions[::-1][:limit]

    def list_runs(self, trip_id: str, limit: int = 50) -> list[RunRecord]:
        stored = self.state["runs"].get(trip_id, {}).values()
        runs = sorted((RunRecord.model_validate(v) for v in stored), key=lambda r: r.at)
        return runs[::-1][:limit]

    def list_drafts(self, trip_id: str) -> list[Draft]:
        drafts = [Draft.model_validate(v) for v in self.state["drafts"].values()]
        mine = [d for d in drafts if d.trip_id == trip_id]
        return sorted(mine, key=lambda d: d.created_at, reverse=True)

    def find_draft(self, draft_id: str) -> Draft | None:
        found = (v for k, v in self.state["drafts"].items() if k.endswith(f"|{draft_id}"))
        value = next(found, None)
        return Draft.model_validate(value) if value else None

    def set_draft_status(
        self, draft: Draft, status: DraftStatus, *, expect: DraftStatus, reason: str | None = None
    ) -> bool:
        current = self.get_draft(draft.trip_id, draft.draft_id)
        if current is None or current.status != expect:
            return False
        self.put_draft(current.model_copy(update={"status": status, "status_reason": reason}))
        return True


# --- DynamoDB + S3 -----------------------------------------------------------------------------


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
        import os

        import boto3

        dynamodb = boto3.resource("dynamodb", region_name=config.REGION)
        table = dynamodb.Table(os.environ[keys.TABLE_NAME_ENV])
        bucket = os.environ.get(keys.BUCKET_ENV)
        s3 = boto3.client("s3", region_name=config.REGION) if bucket else None
        return cls(table, s3, bucket)

    def _get(self, pk: str, sk: str) -> dict[str, Any] | None:
        return self.table.get_item(Key={keys.PK_ATTR: pk, keys.SK_ATTR: sk}).get("Item")

    def _put(self, pk: str, sk: str, model: BaseModel, ttl: int | None = None) -> None:
        item = {keys.PK_ATTR: pk, keys.SK_ATTR: sk, **_ddb_item(model)}
        if ttl is not None:
            item[keys.TTL_ATTR] = ttl
        self.table.put_item(Item=item)

    @staticmethod
    def _paginate(operation: Callable[..., dict[str, Any]], **kwargs: Any) -> list[dict]:
        items: list[dict] = []
        while True:
            page = operation(**kwargs)
            items.extend(page.get("Items", []))
            if "LastEvaluatedKey" not in page:
                return items
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def _query_prefix(self, pk: str, prefix: str) -> list[dict]:
        """All items under ``pk`` whose SK starts with ``prefix``, ascending by SK."""
        from boto3.dynamodb.conditions import Key

        items = self._paginate(
            self.table.query,
            KeyConditionExpression=Key(keys.PK_ATTR).eq(pk) & Key(keys.SK_ATTR).begins_with(prefix),
        )
        return [i for i in items if i[keys.PK_ATTR] == pk and i[keys.SK_ATTR].startswith(prefix)]

    def _newest(self, pk: str, prefix: str) -> dict | None:
        """Newest item under ``pk`` with SK prefix ``prefix`` (time-sortable SKs only)."""
        from boto3.dynamodb.conditions import Key

        page = self.table.query(  # one page on purpose: Limit=1 also sets LastEvaluatedKey
            KeyConditionExpression=Key(keys.PK_ATTR).eq(pk) & Key(keys.SK_ATTR).begins_with(prefix),
            ScanIndexForward=False,
            Limit=1,
        )
        items = page.get("Items", [])
        return items[0] if items else None

    # collector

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

    def save_raw(self, key: str, body: str) -> None:
        if self.s3 is None or not self.bucket:
            return
        content_type = "application/json" if key.endswith(".json") else "application/xml"
        self.s3.put_object(
            Bucket=self.bucket, Key=key, Body=body.encode("utf-8"), ContentType=content_type
        )

    def active_trips(self, now: datetime) -> list[tuple[Trip, list[TripDay]]]:
        return [(trip, self.get_trip_days(trip.trip_id)) for trip in self.list_active_trips(now)]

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

    # agent

    def get_trip(self, trip_id: str) -> Trip | None:
        item = self._get(keys.trip_pk(trip_id), keys.meta_sk())
        return Trip.model_validate(_strip_keys(item)) if item else None

    def get_trip_days(self, trip_id: str) -> list[TripDay]:
        items = self._query_prefix(keys.trip_pk(trip_id), "DAY#")
        return sorted((TripDay.model_validate(_strip_keys(i)) for i in items), key=lambda d: d.date)

    def list_active_trips(self, now: datetime) -> list[Trip]:
        from boto3.dynamodb.conditions import Attr

        metas = self._paginate(
            self.table.scan,
            FilterExpression=Attr(keys.SK_ATTR).eq(keys.meta_sk())
            & Attr(keys.PK_ATTR).begins_with(keys.trip_pk("")),
        )
        trips = [  # filters re-checked in Python: cheap, and keeps fakes simple
            Trip.model_validate(_strip_keys(item))
            for item in metas
            if item[keys.SK_ATTR] == keys.meta_sk()
            and item[keys.PK_ATTR].startswith(keys.trip_pk(""))
        ]
        return [t for t in trips if _not_ended(t, now)]

    def put_signals(self, signals: list[RoadSignal]) -> int:
        with self.table.batch_writer() as batch:
            for sig in signals:
                sk = keys.sig_sk(sig.reported_at, signal_hash(sig))
                ttl = keys.ttl_in(SIGNAL_TTL_DAYS, now=sig.fetched_at)
                for seg in dict.fromkeys(sig.segment_ids):  # one copy per segment it names
                    batch.put_item(
                        Item={
                            keys.PK_ATTR: keys.seg_pk(seg),
                            keys.SK_ATTR: sk,
                            keys.TTL_ATTR: ttl,
                            **_ddb_item(sig),
                        }
                    )
        return len(signals)

    def signals_for_segments(self, segment_ids: Iterable[str], since: datetime) -> list[RoadSignal]:
        from boto3.dynamodb.conditions import Key

        lower = keys.sig_sk(since, "")  # "SIG#<since>#": every SK at or after ``since``
        found: dict[str, RoadSignal] = {}
        for seg in dict.fromkeys(segment_ids):
            pk = keys.seg_pk(seg)
            items = self._paginate(
                self.table.query,
                KeyConditionExpression=Key(keys.PK_ATTR).eq(pk)
                & Key(keys.SK_ATTR).between(lower, "SIG#~"),
            )
            for item in items:
                sk = item[keys.SK_ATTR]
                if item[keys.PK_ATTR] == pk and sk.startswith("SIG#") and sk >= lower:
                    found.setdefault(sk, RoadSignal.model_validate(_strip_keys(item)))
        return sorted(found.values(), key=lambda s: s.reported_at)

    def latest_weather(self, segment_ids: Iterable[str]) -> dict[str, WeatherSnapshot]:
        result = {}
        for seg in dict.fromkeys(segment_ids):
            item = self._newest(keys.seg_pk(seg), "WX#")
            if item is not None:
                result[seg] = WeatherSnapshot.model_validate(_strip_keys(item))
        return result

    def latest_decision(self, trip_id: str) -> Decision | None:
        item = self._newest(keys.trip_pk(trip_id), "DECISION#")
        return Decision.model_validate(_strip_keys(item)) if item else None

    def put_decision(self, decision: Decision) -> None:
        self._put(keys.trip_pk(decision.trip_id), keys.decision_sk(decision.at), decision)

    def put_draft(self, draft: Draft) -> None:
        self._put(keys.trip_pk(draft.trip_id), keys.draft_sk(draft.draft_id), draft)
        self.table.put_item(  # pointer: Telegram's approve:<draft_id> carries no trip id
            Item={
                keys.PK_ATTR: keys.draft_pk(draft.draft_id),
                keys.SK_ATTR: keys.meta_sk(),
                "trip_id": draft.trip_id,
            }
        )

    def put_run(self, run: RunRecord) -> None:
        ttl = keys.ttl_in(keys.RUN_TTL_DAYS, now=run.at)
        self._put(keys.trip_pk(run.trip_id), keys.run_sk(run.at), run, ttl)

    def get_draft(self, trip_id: str, draft_id: str) -> Draft | None:
        item = self._get(keys.trip_pk(trip_id), keys.draft_sk(draft_id))
        return Draft.model_validate(_strip_keys(item)) if item else None

    # api

    def put_trip(self, trip: Trip, days: list[TripDay]) -> None:
        """Write the trip and exactly these days (days from an earlier version are removed)."""
        pk = keys.trip_pk(trip.trip_id)
        wanted = {keys.day_sk(d.date) for d in days}
        stale = [i[keys.SK_ATTR] for i in self._query_prefix(pk, "DAY#")]
        with self.table.batch_writer() as batch:
            for sk in stale:
                if sk not in wanted:
                    batch.delete_item(Key={keys.PK_ATTR: pk, keys.SK_ATTR: sk})
            batch.put_item(Item={keys.PK_ATTR: pk, keys.SK_ATTR: keys.meta_sk(), **_ddb_item(trip)})
            for day in days:
                batch.put_item(
                    Item={keys.PK_ATTR: pk, keys.SK_ATTR: keys.day_sk(day.date), **_ddb_item(day)}
                )

    def list_decisions(self, trip_id: str, limit: int = 50) -> list[Decision]:
        from boto3.dynamodb.conditions import Key

        page = self.table.query(  # newest first, one page of at most ``limit``
            KeyConditionExpression=Key(keys.PK_ATTR).eq(keys.trip_pk(trip_id))
            & Key(keys.SK_ATTR).begins_with("DECISION#"),
            ScanIndexForward=False,
            Limit=limit,
        )
        return [Decision.model_validate(_strip_keys(i)) for i in page.get("Items", [])][:limit]

    def list_runs(self, trip_id: str, limit: int = 50) -> list[RunRecord]:
        from boto3.dynamodb.conditions import Key

        page = self.table.query(  # newest first, one page of at most ``limit``
            KeyConditionExpression=Key(keys.PK_ATTR).eq(keys.trip_pk(trip_id))
            & Key(keys.SK_ATTR).begins_with("RUN#"),
            ScanIndexForward=False,
            Limit=limit,
        )
        return [RunRecord.model_validate(_strip_keys(i)) for i in page.get("Items", [])][:limit]

    def list_drafts(self, trip_id: str) -> list[Draft]:
        items = self._query_prefix(keys.trip_pk(trip_id), "DRAFT#")
        drafts = [Draft.model_validate(_strip_keys(i)) for i in items]
        return sorted(drafts, key=lambda d: d.created_at, reverse=True)

    def find_draft(self, draft_id: str) -> Draft | None:
        pointer = self._get(keys.draft_pk(draft_id), keys.meta_sk())
        return self.get_draft(pointer["trip_id"], draft_id) if pointer else None

    def set_draft_status(
        self, draft: Draft, status: DraftStatus, *, expect: DraftStatus, reason: str | None = None
    ) -> bool:
        from botocore.exceptions import ClientError

        try:
            self.table.update_item(
                Key={
                    keys.PK_ATTR: keys.trip_pk(draft.trip_id),
                    keys.SK_ATTR: keys.draft_sk(draft.draft_id),
                },
                UpdateExpression="SET #s = :new, status_reason = :reason",
                ConditionExpression="#s = :expect",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":new": status, ":expect": expect, ":reason": reason},
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise
        return True
