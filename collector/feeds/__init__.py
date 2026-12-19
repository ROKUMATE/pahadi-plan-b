"""Feed adapters (owner: @B).

Each module (openmeteo, sachet, imd, news) exposes the same two functions:

    fetch(*, since: datetime | None = None) -> list[FeedItem]   # network: fetch + parse
    parse(raw: ..., *, fetched_at: datetime) -> list[FeedItem]  # pure: unit-test offline

Rules for every adapter:
  * item_id = shared.schemas.feed_item_id(url, title, published)
  * matched_segments = shared.corridor.match_segments(f"{title} {summary}")
  * published must be timezone-aware (sources are usually IST, +05:30)
  * never raise on one bad entry: log it and skip, so one broken feed can't stop the run
"""
