"""Open-Meteo forecast adapter (no API key). Stubs only (owner: @B).

Source: https://api.open-meteo.com/v1/forecast with hourly snowfall + temperature_2m for each
segment's points (shared.corridor.SEGMENTS). One FeedItem per segment per run, e.g.
title "SOL-ATS: 12 cm snow next 12 h, min -4 °C", matched_segments=[segment id].

TODO(@B): agree with @A whether the agent reads weather from these FeedItems or calls
Open-Meteo itself (agent.tools.get_weather) — there is no weather schema in shared/ yet.
"""

from datetime import datetime

from shared.schemas import FeedItem


def fetch(*, since: datetime | None = None) -> list[FeedItem]:
    """Fetch the next-12h forecast for every corridor segment and return FeedItems."""
    raise NotImplementedError


def parse(raw: dict, *, segment_id: str, fetched_at: datetime) -> list[FeedItem]:
    """Turn one Open-Meteo JSON response for ``segment_id`` into FeedItems."""
    raise NotImplementedError
