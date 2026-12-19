"""IMD warnings adapter (Meteorological Centre Shimla district warnings / nowcasts).
Stubs only (owner: @B).

Source: IMD's public warning pages/feeds for Himachal Pradesh (confirm format: RSS, JSON or
HTML). Emit one FeedItem per district warning that touches the corridor.
"""

from datetime import datetime

from shared.schemas import FeedItem


def fetch(*, since: datetime | None = None) -> list[FeedItem]:
    """Fetch current IMD warnings for Himachal Pradesh and return FeedItems."""
    raise NotImplementedError


def parse(raw: bytes, *, fetched_at: datetime) -> list[FeedItem]:
    """Parse an IMD warnings document into FeedItems."""
    raise NotImplementedError
