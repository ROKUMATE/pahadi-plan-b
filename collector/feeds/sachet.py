"""SACHET (NDMA) all-India CAP alert adapter.

Despite the .xml name, the URL serves an HTML listing (checked with an XML Accept header too):

    <dd><a href=".../FetchXMLFile?identifier=...">alert text</a></dd>
    <dt><br><span class="comments">Sat, 19 Dec 2026 06:34:18 GMT</span></dt>

About half the alerts are Hindi and many only carry their area inside the linked CAP XML, so
text matching finds the English, district-named ones (e.g. IMD avalanche/snow warnings for
"Kullu, Lahul and Spiti"). If the server ever returns real RSS, that is parsed instead.
"""

from datetime import datetime
from html.parser import HTMLParser

from collector.feeds import alert_item, alerts_from_rss, http_get, parse_rfc822, rss_entries
from shared.schemas import FeedItem

URL = "https://sachet.ndma.gov.in/cap_public_website/rss/rss_india.xml"


def fetch() -> str:
    return http_get(URL)


class _ListingParser(HTMLParser):
    """Collects (href, text, date) rows from the HTML listing."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[str, str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []
        self._date: list[str] | None = None
        self._pending: tuple[str, str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = dict(attrs)
        if tag == "a" and "FetchXMLFile" in (attr.get("href") or ""):
            self._href, self._text = attr["href"], []
        elif tag == "span" and attr.get("class") == "comments":
            self._date = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self._pending = (self._href, " ".join("".join(self._text).split()))
            self._href = None
        elif tag == "span" and self._date is not None:
            if self._pending is not None:
                self.rows.append((*self._pending, "".join(self._date).strip()))
                self._pending = None
            self._date = None

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)
        elif self._date is not None:
            self._date.append(data)


def _is_rss(raw: str) -> bool:
    head = raw.lstrip()[:500].lower()
    return head.startswith("<?xml") or "<rss" in head


def parse(raw: str, now: datetime) -> list[FeedItem]:
    """Recent alerts about our Himachal districts, as FeedItems (summary = full alert text)."""
    if _is_rss(raw):
        return alerts_from_rss(raw, now, "sachet")

    listing = _ListingParser()
    listing.feed(raw)
    listing.close()
    items = []
    for href, text, date in listing.rows:
        published = parse_rfc822(date)
        if published is None:
            continue
        item = alert_item("sachet", href, text, published, now)
        if item is not None:
            items.append(item)
    return items


def entry_count(raw: str) -> int:
    """Alerts in the document, before filtering."""
    if _is_rss(raw):
        return len(rss_entries(raw))
    listing = _ListingParser()
    listing.feed(raw)
    listing.close()
    return len(listing.rows)
