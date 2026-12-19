"""Demo replay: push a scripted snow event through the real agent pipeline, so a demo never
depends on what the live news happens to say.

replay/items.json holds four FeedItems (feed "replay", summaries filled, no URLs) modelled on the
Dec 5 2026 Atal Tunnel snow event: one-way traffic through the tunnel, 4x4-only beyond Solang,
200+ vehicles guided back overnight, snow at Rohtang/Gramphu. The text is written for this demo
in our own words; it is not copied reporting. ``shift`` re-dates the items to the last 20
minutes, so they score as fresh. From the repo root:

    python -m replay.replay --local --demo-dates --notify print|telegram [--trip-id ID] [--browser]
"""

import argparse
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import TypeAdapter

from shared.schemas import AgentPayload, FeedItem, feed_item_id
from shared.store import LOCAL_DIR, LocalStore

ITEMS_PATH = Path(__file__).with_name("items.json")
DEFAULT_TRIP_ID = "fam-manali-dec26"
OLDEST = timedelta(minutes=20)
NEWEST = timedelta(minutes=5)


def load_items(path: Path = ITEMS_PATH) -> list[FeedItem]:
    """Load and validate the replay items."""
    return TypeAdapter(list[FeedItem]).validate_json(path.read_bytes())


def shift(items: list[FeedItem], now: datetime, trip_id: str = DEFAULT_TRIP_ID) -> AgentPayload:
    """Re-date ``items`` (in their original order) to now-20min .. now-5min, evenly spaced, and
    rebuild their ids (the id hashes ``published`` when there is no URL)."""
    ordered = sorted(items, key=lambda i: i.published)
    step = (OLDEST - NEWEST) / max(1, len(ordered) - 1)
    shifted = []
    for n, item in enumerate(ordered):
        published = now - OLDEST + step * n
        shifted.append(
            item.model_copy(
                update={
                    "published": published,
                    "item_id": feed_item_id(item.url, item.title, published),
                }
            )
        )
    return AgentPayload(trip_id=trip_id, new_items=shifted, replay=True, trigger="replay")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay the scripted snow event.")
    parser.add_argument("--local", action="store_true", help="run the pipeline in-process")
    parser.add_argument("--demo-dates", action="store_true", help="shift the trip to start today")
    parser.add_argument("--notify", choices=["print", "telegram"], default="print")
    parser.add_argument("--trip-id", default=DEFAULT_TRIP_ID)
    parser.add_argument("--browser", action="store_true", help="let extraction read articles")
    args = parser.parse_args(argv)
    if not args.local:
        parser.error("only --local is supported for now (in-process pipeline)")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    from agent import pipeline  # agent deps are only needed when actually replaying
    from agent.notify import make_notifier

    now = datetime.now(UTC)
    payload = shift(load_items(), now, args.trip_id)
    report = pipeline.run(
        payload,
        LocalStore(LOCAL_DIR, demo_dates=args.demo_dates),
        make_notifier(args.notify),
        now,
        use_browser=args.browser,
    )
    print(pipeline.format_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
