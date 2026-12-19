#!/usr/bin/env python3
"""Put the demo trip back to a clean "nothing has happened yet" state, with today's dates.

Deletes the demo trip's decisions, run records and hotel drafts (and each draft's lookup row),
plus the road signals on the trip's segments from the last 24 hours (so a replay sees an empty
corridor), then re-seeds the trip so day 1 = today (IST), exactly like seed_demo_trip.py.
Weather snapshots, other trips and older signals are left alone. Prints the dashboard URL.

    AWS_PROFILE=ppb DEMO_CHAT_ID=... DEMO_HOTEL_EMAIL=... python scripts/demo_reset.py [--dry-run]

A replay on an unchanged state sends no alert, so run this before every take.
"""

import argparse
import os
import sys
from datetime import UTC, datetime, timedelta

from _common import client, config, stack_outputs
from seed_demo_trip import demo_trip

from shared import keys
from shared.corridor import IST
from shared.store import DynamoStore

DEMO_TRIP_ID = "fam-manali-dec26"
APP_NAME = "pahadi-plan-b-web"
SIGNAL_WINDOW = timedelta(hours=24)
PREFIXES = ("DECISION#", "RUN#", "DRAFT#")


def signal_range(now: datetime) -> tuple[str, str]:
    """SK bounds (inclusive) for signals reported in the last 24 h: ``SIG#<iso>#<hash>``."""
    return keys.sig_sk(now - SIGNAL_WINDOW, ""), "SIG#9"  # "9" sorts after any year digit


def delete_items(table, items: list[dict]) -> None:
    with table.batch_writer() as batch:
        for item in items:
            batch.delete_item(
                Key={keys.PK_ATTR: item[keys.PK_ATTR], keys.SK_ATTR: item[keys.SK_ATTR]}
            )


def query(table, pk: str, sk_between: tuple[str, str] | None = None, prefix: str | None = None):
    from boto3.dynamodb.conditions import Key

    cond = Key(keys.PK_ATTR).eq(pk)
    if sk_between:
        cond &= Key(keys.SK_ATTR).between(*sk_between)
    elif prefix:
        cond &= Key(keys.SK_ATTR).begins_with(prefix)
    items, kwargs = [], {"KeyConditionExpression": cond}
    while True:
        page = table.query(**kwargs)
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            return items
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def dashboard_url(trip_id: str) -> str:
    """The Amplify app's URL (looked up by name; ``PPB_WEB_URL`` overrides)."""
    if os.environ.get("PPB_WEB_URL"):
        return f"{os.environ['PPB_WEB_URL'].rstrip('/')}/trip/{trip_id}"
    for app in client("amplify").list_apps()["apps"]:
        if app["name"] == APP_NAME:
            return f"https://main.{app['defaultDomain']}/trip/{trip_id}"
    return f"(Amplify app {APP_NAME} not found)/trip/{trip_id}"


def scheduler_state() -> str:
    outputs = stack_outputs("PpbCollector")
    name = outputs.get("ScheduleName")
    if not name:
        return "unknown"
    return client("scheduler").get_schedule(Name=name)["State"]


def main() -> int:
    import boto3

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--trip", default=DEMO_TRIP_ID)
    ap.add_argument(
        "--dry-run", action="store_true", help="count what would be deleted, change nothing"
    )
    args = ap.parse_args()

    chat_id = os.environ.get("DEMO_CHAT_ID", "").strip()
    hotel = os.environ.get("DEMO_HOTEL_EMAIL", "").strip()
    if not chat_id and not args.dry_run:
        print("DEMO_CHAT_ID is not set: alerts for this trip would go nowhere", file=sys.stderr)
        return 2
    table_name = os.environ.get(keys.TABLE_NAME_ENV) or stack_outputs("PpbCore")["TableName"]
    table = boto3.resource("dynamodb", region_name=config.REGION).Table(table_name)
    now = datetime.now(UTC)
    pk = keys.trip_pk(args.trip)

    # what to delete: the trip's own history ...
    doomed: dict[str, list[dict]] = {}
    for prefix in PREFIXES:
        doomed[prefix.rstrip("#").lower() + "s"] = query(table, pk, prefix=prefix)
    pointers = [
        {keys.PK_ATTR: f"DRAFT#{d['draft_id']}", keys.SK_ATTR: keys.meta_sk()}
        for d in doomed["drafts"]
        if "draft_id" in d
    ]
    # ... and the signals on its segments (the planned ones and the fixture's) from the last day
    existing = query(table, pk, prefix="DAY#")
    trip, days = demo_trip(datetime.now(IST).date(), chat_id, hotel)
    segments = sorted(
        {s for d in days for s in d.segment_ids}
        | {s for d in existing for s in d.get("segment_ids", [])}
    )
    lo, hi = signal_range(now)
    signals = [
        item for seg in segments for item in query(table, keys.seg_pk(seg), sk_between=(lo, hi))
    ]

    counts = {k: len(v) for k, v in doomed.items()} | {"signals": len(signals)}
    summary = ", ".join(f"{n} {k}" for k, n in counts.items())
    if args.dry_run:
        print(
            f"dry run for {args.trip}: would delete {summary}; would re-seed from {trip.start_date}"
        )
        return 0
    delete_items(table, [i for items in doomed.values() for i in items] + pointers + signals)
    DynamoStore(table).put_trip(trip, days)

    print(f"reset {args.trip}: deleted {summary}")
    print(f"re-seeded {trip.start_date} → {trip.end_date} ({len(days)} days, day 1 = today IST)")
    state = scheduler_state()
    print(
        f"scheduler: {state}" + ("" if state == "ENABLED" else "   <- run scripts/scheduler.sh on")
    )
    print(f"dashboard: {dashboard_url(args.trip)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
