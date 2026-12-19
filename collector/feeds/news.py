"""News RSS adapter. Stubs only (owner: @B).

Source: news search RSS for queries like "Atal Tunnel", "Manali snow", "Lahaul road" plus
Himachal outlets' RSS. Store only title, link, published time and the feed's own short
summary; never scrape or store full article text.
"""

from datetime import datetime

from shared.schemas import FeedItem

QUERIES: list[str] = []  # TODO(@B): search terms, built from shared.corridor aliases


def fetch(*, since: datetime | None = None) -> list[FeedItem]:
    """Fetch recent news items for the corridor and return FeedItems."""
    raise NotImplementedError


def parse(raw: bytes, *, fetched_at: datetime) -> list[FeedItem]:
    """Parse one RSS/Atom document into FeedItems."""
    raise NotImplementedError
