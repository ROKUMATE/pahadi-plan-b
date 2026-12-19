"""Offline parser tests: live samples captured once (tests/samples) + synthetic edge cases."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from collector.feeds import himachal_segments, imd, news, openmeteo, sachet
from shared.corridor import IST, SEGMENTS, match_segments
from shared.schemas import FeedItem, feed_item_id

ALL_SEGMENTS = [seg["id"] for seg in SEGMENTS]
NOW = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)  # 15:30 IST, for synthetic docs


def rfc822(dt: datetime) -> str:
    return dt.strftime("%a, %d %b %Y %H:%M:%S GMT")


def assert_valid_items(items: list[FeedItem], feed: str, now: datetime) -> None:
    for item in items:
        assert item.feed == feed
        assert item.matched_segments
        assert item.published >= now - timedelta(hours=48)
        assert item.item_id == feed_item_id(item.url, item.title, item.published)


# --- Open-Meteo ------------------------------------------------------------------------------


def test_openmeteo_sample(sample, captured_at):
    snapshots = openmeteo.parse(sample("openmeteo.json"), captured_at)
    assert [s.segment_id for s in snapshots] == ALL_SEGMENTS
    by_seg = {s.segment_id: s for s in snapshots}
    assert all(s.fetched_at == captured_at for s in snapshots)
    assert all(s.snowfall_cm_next_24h >= s.snowfall_cm_next_12h for s in snapshots)
    assert by_seg["DEL-CHD"].snowfall_cm_next_12h == 0  # no snow in the plains
    assert by_seg["ATN-SIS"].min_temp_c_next_12h < by_seg["DEL-CHD"].min_temp_c_next_12h
    # MNL-SOL and SOL-ATS share the Solang checkpoint, so they share its snowfall.
    assert by_seg["MNL-SOL"].snowfall_cm_next_12h == by_seg["SOL-ATS"].snowfall_cm_next_12h > 0


def synthetic_forecast(now: datetime, heavy_point: tuple[float, float] | None = None) -> str:
    """Open-Meteo-shaped JSON for every checkpoint: 48 IST hours from today 00:00."""
    start = now.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    times = [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(48)]
    locations = []
    for point in openmeteo.checkpoints():
        heavy = point == heavy_point
        locations.append(
            {
                "latitude": point[0],
                "longitude": point[1],
                "utc_offset_seconds": 19800,
                "hourly": {
                    "time": times,
                    "snowfall": [1.0 if heavy else 0.0] * 48,
                    "temperature_2m": [-6.0 if heavy else 4.0] * 48,
                    "visibility": [150.0 if heavy else None] * 48,
                },
            }
        )
    return json.dumps(locations)


def test_openmeteo_worst_checkpoint_and_windows():
    solang = (32.32, 77.15)  # end of MNL-SOL, start of SOL-ATS
    snaps = {s.segment_id: s for s in openmeteo.parse(synthetic_forecast(NOW, solang), NOW)}
    for seg_id in ("MNL-SOL", "SOL-ATS"):
        assert snaps[seg_id].snowfall_cm_next_12h == 12.0  # 1 cm/h, 12 slots in (now, now+12h]
        assert snaps[seg_id].snowfall_cm_next_24h == 24.0
        assert snaps[seg_id].min_temp_c_next_12h == -6.0
        assert snaps[seg_id].min_visibility_m_next_12h == 150.0
    assert snaps["KUL-MNL"].snowfall_cm_next_12h == 0.0
    assert snaps["KUL-MNL"].min_visibility_m_next_12h is None  # model had no visibility


def test_openmeteo_skips_segments_outside_forecast_window():
    stale = synthetic_forecast(NOW)
    assert openmeteo.parse(stale, NOW + timedelta(days=5)) == []


def test_openmeteo_rejects_wrong_location_count():
    with pytest.raises(ValueError):
        openmeteo.parse(json.dumps(json.loads(synthetic_forecast(NOW))[:3]), NOW)


# --- Himachal filter -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("Avalanche danger above 3000 metres over Chamba, Kinnaur, Kullu, Lahul and Spiti", True),
        ("Heavy snowfall likely in Lahaul & Spiti", True),
        ("Cold wave over Mandi, Kangra and Hamirpur", True),  # Mandi + an HP-only marker
        ("Thunderstorm over Bilaspur, Korba, Mungeli", False),  # Bilaspur, Chhattisgarh
        ("Dense fog over Fatehgarh Sahib and Mandi", False),  # no Himachal marker
        ("Snow in Shimla and Kinnaur", False),  # Himachal, but no corridor district
    ],
)
def test_himachal_filter(text, kept):
    assert bool(himachal_segments(text)) is kept


# --- SACHET ----------------------------------------------------------------------------------


def test_sachet_sample(sample, captured_at):
    items = sachet.parse(sample("sachet.xml"), captured_at)
    assert_valid_items(items, "sachet", captured_at)
    assert len(items) == 1  # the Kullu / Lahul-Spiti avalanche alert, out of 100 entries
    assert "Kullu" in items[0].summary and "FetchXMLFile" in items[0].url
    assert items[0].matched_segments == [
        "MANDI-KUL",
        "KUL-MNL",
        "MNL-SOL",
        "SOL-ATS",
        "ATN-SIS",
        "SIS-KEY",
    ]


def sachet_listing(rows: list[tuple[str, datetime]]) -> str:
    entries = "".join(
        f'<dd><a href="https://sachet.example/FetchXMLFile?identifier={i}">{text}</a></dd>'
        f'<dt><br><span class="comments">{rfc822(at)}</span></dt>'
        for i, (text, at) in enumerate(rows)
    )
    return f"<html><body><dl>{entries}</dl></body></html>"


def test_sachet_listing_filters():
    raw = sachet_listing(
        [
            ("Heavy snowfall over Kullu &amp; Lahaul-Spiti in next 24 hours", NOW),
            ("Heavy snowfall over Kullu in next 24 hours", NOW - timedelta(hours=49)),  # old
            ("Thunderstorm over Bilaspur, Korba in next 3 hours", NOW),  # Chhattisgarh
            ("आपके जनपद में घना कोहरा छा सकता है", NOW),  # Hindi, no district named
        ]
    )
    items = sachet.parse(raw, NOW)
    assert [i.title for i in items] == ["Heavy snowfall over Kullu & Lahaul-Spiti in next 24 hours"]
    assert items[0].url.endswith("identifier=0")


def test_sachet_rss_fallback():
    raw = rss([("Snowfall warning for Lahaul and Spiti", "Roads may close", NOW)])
    items = sachet.parse(raw, NOW)
    assert [i.feed for i in items] == ["sachet"]


# --- IMD -------------------------------------------------------------------------------------


def rss(rows: list[tuple[str, str, datetime]]) -> str:
    items = "".join(
        f"<item><title>{title}</title><link>https://cap.example/{i}.xml</link>"
        f"<description>{desc}</description><pubDate>{rfc822(at)}</pubDate></item>"
        for i, (title, desc, at) in enumerate(rows)
    )
    return (
        f'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>{items}</channel></rss>'
    )


def test_imd_sample_is_empty_today(sample, captured_at):
    assert imd.parse(sample("imd.xml"), captured_at) == []


def test_imd_rss_filters():
    raw = rss(
        [
            ("Orange alert: heavy snow", "Kullu, Lahaul and Spiti districts", NOW),
            ("Yellow alert: fog", "Bilaspur, Raigarh", NOW),
            ("Orange alert: heavy snow", "Kullu", NOW - timedelta(days=3)),
        ]
    )
    items = imd.parse(raw, NOW)
    assert_valid_items(items, "imd", NOW)
    assert len(items) == 1 and items[0].summary.startswith("Orange alert")


# --- News ------------------------------------------------------------------------------------


@pytest.mark.parametrize("query", news.QUERIES)
def test_news_samples(sample, captured_at, query):
    items = news.parse(sample(f"news-{news.slug(query)}.xml"), captured_at)
    assert_valid_items(items, "news", captured_at)
    for item in items:
        assert item.summary is None  # never store article text
        assert item.matched_segments == match_segments(item.title)


def test_news_sample_has_the_sissu_item(sample, captured_at):
    items = news.parse(sample("news-atal-tunnel-snow.xml"), captured_at)
    assert [i.matched_segments for i in items] == [["ATN-SIS"]]


def test_news_matches_title_only_and_drops_old():
    raw = rss(
        [
            ("Atal Tunnel closed after fresh snow - Example Times", "", NOW),
            ("Weather update - Example Times", "Atal Tunnel shut", NOW),  # alias only in desc
            ("Manali roads reopen - Example Times", "", NOW - timedelta(hours=60)),  # old
        ]
    )
    items = news.parse(raw, NOW)
    assert [i.title for i in items] == ["Atal Tunnel closed after fresh snow - Example Times"]
    assert items[0].summary is None


def test_news_slug():
    assert news.slug("Lahaul Spiti road snowfall") == "lahaul-spiti-road-snowfall"
