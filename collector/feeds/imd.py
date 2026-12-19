"""IMD CAP alert RSS adapter (via the public cap-sources mirror used by alert hubs).

Standard RSS 2.0: <item><title/><link (CAP XML)/><description/><pubDate/></item>. Filtering is
the same as SACHET: recent, and about our Himachal districts. Note: when the sample was captured
(2026-12-19) this mirror had no items and a lastBuildDate of 2026-09-27.
"""

from datetime import datetime

from collector.feeds import alerts_from_rss, http_get, rss_entries
from shared.schemas import FeedItem

URL = "https://cap-sources.s3.amazonaws.com/in-imd-en/rss.xml"


def fetch() -> str:
    return http_get(URL)


def parse(raw: str, now: datetime) -> list[FeedItem]:
    return alerts_from_rss(raw, now, "imd")


def entry_count(raw: str) -> int:
    return len(rss_entries(raw))
