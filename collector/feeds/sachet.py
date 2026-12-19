"""SACHET (NDMA) CAP alert adapter. Stubs only (owner: @B).

Source: the public CAP/RSS alert feed linked from sachet.ndma.gov.in (confirm the exact URL).
Keep alerts for Himachal Pradesh whose area/description mentions corridor districts
(Lahaul and Spiti, Kullu, Mandi, Bilaspur). Severity colour (yellow/orange/red) and the
alert's own effective time belong in the summary / published fields.
"""

from datetime import datetime

from shared.schemas import FeedItem


def fetch(*, since: datetime | None = None) -> list[FeedItem]:
    """Fetch current SACHET alerts for Himachal Pradesh and return FeedItems."""
    raise NotImplementedError


def parse(raw: bytes, *, fetched_at: datetime) -> list[FeedItem]:
    """Parse a SACHET RSS/CAP XML document into FeedItems."""
    raise NotImplementedError
