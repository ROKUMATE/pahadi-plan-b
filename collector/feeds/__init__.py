"""Feed adapters (owner: @B) and the helpers they share.

Each module (openmeteo, sachet, imd, news) exposes:

    fetch(...) -> str                       # one HTTP GET, raw body (network)
    parse(raw: str, now: datetime) -> list  # pure; unit-tested offline on tests/samples/

Rules for every adapter:
  * item_id = shared.schemas.feed_item_id(url, title, published)
  * published must be timezone-aware; items older than MAX_AGE are dropped
  * skip bad entries instead of raising, so one odd entry can't sink the feed
"""

import calendar
import html
import io
import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

import feedparser
import httpx

from shared.corridor import SEGMENTS, match_districts, match_segments
from shared.schemas import FeedItem, FeedName, feed_item_id

USER_AGENT = "pahadi-plan-b/0.1 hackathon"
TIMEOUT_S = 10.0
MAX_AGE = timedelta(hours=48)
TITLE_MAX = 160

# Places that only exist in Himachal Pradesh. Kullu and Lahaul-Spiti are HP-only districts;
# "Mandi" and "Bilaspur" alone are not (Bilaspur, Chhattisgarh; Mandi Gobindgarh, Punjab), so
# an alert naming only those needs one of these markers too. Real alerts often skip the
# state name, e.g. "...over Chamba, Kinnaur, Kullu, Lahul and Spiti in next 24 hours".
_HIMACHAL_MARKERS = re.compile(
    r"(?<![0-9A-Za-z])(?:himachal|kullu|laha?ul|spiti|kinnaur|kangra|shimla|solan|sirmaur"
    r"|sirmour|manali)(?![0-9A-Za-z])",
    re.IGNORECASE,
)


def http_get(url: str, params: dict[str, str | int] | None = None) -> str:
    """GET ``url`` with our User-Agent and a 10 s timeout; raise on HTTP errors."""
    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(timeout=TIMEOUT_S, headers=headers, follow_redirects=True) as client:
        response = client.get(url, params=params)
        response.raise_for_status()
        return response.text


def rss_entries(raw: str) -> list[feedparser.FeedParserDict]:
    """Parse an RSS/Atom document from a string.

    Passed as a byte stream on purpose: given a str, feedparser would treat a URL-looking
    string as something to fetch and a path-looking one as a file to open.
    """
    parsed = feedparser.parse(
        io.BytesIO(raw.encode("utf-8")),
        response_headers={"content-type": "application/xml; charset=utf-8"},
    )
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"unparseable feed: {parsed.get('bozo_exception')!r}")
    return parsed.entries


def entry_published(entry: feedparser.FeedParserDict) -> datetime | None:
    """The entry's published (or updated) time as an aware UTC datetime, if it has one."""
    for key in ("published_parsed", "updated_parsed"):
        struct = entry.get(key)
        if struct:
            return datetime.fromtimestamp(calendar.timegm(struct), UTC)
    return None


def is_recent(published: datetime, now: datetime) -> bool:
    """Within MAX_AGE of ``now`` (future-dated items are kept)."""
    return published >= now - MAX_AGE


def parse_rfc822(value: str) -> datetime | None:
    """RFC 822 date ("Sat, 19 Dec 2026 06:34:18 GMT") → aware datetime, or None."""
    try:
        parsed = parsedate_to_datetime(value.strip())
    except (TypeError, ValueError, IndexError):
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def plain_text(value: str | None) -> str:
    """Strip tags, unescape entities and collapse whitespace."""
    if not value:
        return ""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value)).split())


def short_title(text: str) -> str:
    return text if len(text) <= TITLE_MAX else text[: TITLE_MAX - 1].rstrip() + "…"


def himachal_segments(text: str) -> list[str]:
    """Corridor segments for an official alert's text, or [] if it isn't about the Himachal
    districts we cover. Union of match_districts and match_segments, corridor order."""
    if not match_districts(text) or not _HIMACHAL_MARKERS.search(text):
        return []
    hits = set(match_districts(text)) | set(match_segments(text))
    return [seg["id"] for seg in SEGMENTS if seg["id"] in hits]


def alert_item(
    feed: FeedName, url: str | None, text: str, published: datetime, now: datetime
) -> FeedItem | None:
    """FeedItem for an official alert if it's recent and about our Himachal districts."""
    segments = himachal_segments(text)
    if not text or not segments or not is_recent(published, now):
        return None
    title = short_title(text)
    return FeedItem(
        item_id=feed_item_id(url, title, published),
        feed=feed,
        title=title,
        url=url,
        published=published,
        summary=text,
        matched_segments=segments,
    )


def alerts_from_rss(raw: str, now: datetime, feed: FeedName) -> list[FeedItem]:
    """Official alerts from an RSS doc: title + description + any CAP areaDesc fields."""
    items = []
    for entry in rss_entries(raw):
        published = entry_published(entry)
        if published is None:
            continue
        parts = [entry.get("title"), entry.get("summary")]
        parts += [value for key, value in entry.items() if key.endswith("areadesc")]
        text = plain_text(" ".join(p for p in parts if isinstance(p, str)))
        item = alert_item(feed, entry.get("link"), text, published, now)
        if item is not None:
            items.append(item)
    return items
