#!/usr/bin/env python3
"""Write the fixture trip to DynamoDB with its days shifted so day 1 = today (IST), the chat
from DEMO_CHAT_ID and the hotel email from DEMO_HOTEL_EMAIL. Safe to re-run (days replaced).

    AWS_PROFILE=ppb DEMO_CHAT_ID=... DEMO_HOTEL_EMAIL=... python scripts/seed_demo_trip.py
"""

import os
import sys
from datetime import date, datetime

from _common import client, config, stack_outputs

from shared.corridor import IST
from shared.schemas import Trip, TripDay
from shared.store import FIXTURES_DIR, DynamoStore, shift_to_today


def demo_trip(today: date, chat_id: str | None, hotel_email: str | None):
    from pydantic import TypeAdapter

    trip = Trip.model_validate_json((FIXTURES_DIR / "trip.json").read_bytes())
    days = TypeAdapter(list[TripDay]).validate_json((FIXTURES_DIR / "trip_days.json").read_bytes())
    (trip,), days = shift_to_today([trip], days, today)
    trip = trip.model_copy(update={"chat_id": chat_id or None, "hotel_email": hotel_email or None})
    return trip, days


def main() -> int:
    import boto3

    chat_id = os.environ.get("DEMO_CHAT_ID", "").strip()
    hotel = os.environ.get("DEMO_HOTEL_EMAIL", "").strip()
    if not chat_id:
        print("DEMO_CHAT_ID is not set: alerts for this trip would go nowhere", file=sys.stderr)
        return 2
    table_name = (
        os.environ.get("PPB_TABLE")
        or stack_outputs("PpbCore", client("cloudformation"))["TableName"]
    )
    table = boto3.resource("dynamodb", region_name=config.REGION).Table(table_name)
    trip, days = demo_trip(datetime.now(IST).date(), chat_id, hotel)
    DynamoStore(table).put_trip(trip, days)
    print(f"seeded {trip.trip_id} in {table_name}: {trip.start_date} → {trip.end_date}")
    for day in days:
        print(f"  {day.date:%a %d %b}  {', '.join(day.segment_ids):34} {day.activity}")
    hotel_note = "set" if hotel else "not set (drafts go to DEMO_HOTEL_EMAIL)"
    print(f"chat_id: set   hotel_email: {hotel_note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
