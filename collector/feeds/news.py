"""Google News RSS search adapter. Stores title, link and published time only: never
article text (summary is always None)."""

import re
from datetime import datetime

from collector.feeds import entry_published, http_get, is_recent, plain_text, rss_entries
from shared.corridor import match_segments
from shared.schemas import FeedItem, feed_item_id

URL = "https://news.google.com/rss/search"
QUERIES: list[str] = [
    "Atal Tunnel snow",
    "Manali road closed snow",
    "Lahaul Spiti road snowfall",
]


def slug(query: str) -> str:
    """Stable file/key name for a query: "Atal Tunnel snow" → "atal-tunnel-snow"."""
    return re.sub(r"[^a-z0-9]+", "-", query.lower()).strip("-")


def fetch(query: str) -> str:
    return http_get(URL, {"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})


def parse(raw: str, now: datetime) -> list[FeedItem]:
    """Recent entries whose TITLE names a corridor place."""
    items = []
    for entry in rss_entries(raw):
        title, link = plain_text(entry.get("title")), entry.get("link")
        published = entry_published(entry)
        if not title or not link or published is None or not is_recent(published, now):
            continue
        segments = match_segments(title)
        if not segments:
            continue
        items.append(
            FeedItem(
                item_id=feed_item_id(link, title, published),
                feed="news",
                title=title,
                url=link,
                published=published,
                summary=None,
                matched_segments=segments,
            )
        )
    return items


def entry_count(raw: str) -> int:
    return len(rss_entries(raw))
