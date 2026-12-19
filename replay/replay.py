"""Demo replay (owner: @B): push scripted FeedItems through the real pipeline on demand.

replay/items.json holds a JSON list of FeedItem dicts with ``feed: "replay"`` (build ids with
shared.schemas.feed_item_id). Usage, from repo root, once implemented:

    python -m replay.replay --trip-id fam-manali-dec26 --local    # POST to localhost:8080
    python -m replay.replay --trip-id fam-manali-dec26            # invoke deployed runtime
"""

import argparse
from pathlib import Path

from shared.schemas import AgentPayload, FeedItem

ITEMS_PATH = Path(__file__).with_name("items.json")


def load_items(path: Path = ITEMS_PATH) -> list[FeedItem]:
    """Load and validate replay items."""
    raise NotImplementedError


def send(payload: AgentPayload, *, local: bool) -> dict:
    """Send ``payload`` (with replay=True) to the local agent server or the deployed runtime."""
    raise NotImplementedError


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint: parse args, load items, build the AgentPayload, send, print result."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trip-id", required=True)
    parser.add_argument("--local", action="store_true", help="target python -m agent.app")
    parser.parse_args(argv)
    raise NotImplementedError("TODO(@B)")


if __name__ == "__main__":
    raise SystemExit(main())
