from datetime import UTC, datetime

import pytest

from shared.corridor import (
    DISTRICT_SEGMENTS,
    IST,
    SEGMENT_BY_ID,
    SEGMENTS,
    match_districts,
    match_segments,
)


def test_segment_table_is_consistent():
    ids = [seg["id"] for seg in SEGMENTS]
    assert ids == [
        "DEL-CHD",
        "CHD-MANDI",
        "MANDI-KUL",
        "KUL-MNL",
        "MNL-SOL",
        "SOL-ATS",
        "ATN-SIS",
        "SIS-KEY",
    ]
    assert set(SEGMENT_BY_ID) == set(ids)
    for seg in SEGMENTS:
        assert len(seg["points"]) >= 2
        for lat, lon in seg["points"]:
            assert 28 <= lat <= 33 and 76 <= lon <= 78


def test_aliases_are_unambiguous():
    seen: dict[str, str] = {}
    for seg in SEGMENTS:
        for alias in seg["aliases"]:
            key = alias.lower()
            assert key not in seen, f"{alias!r} in both {seen[key]} and {seg['id']}"
            seen[key] = seg["id"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Atal Tunnel closed after snowfall", ["SOL-ATS"]),
        ("ATAL TUNNEL closed", ["SOL-ATS"]),  # case-insensitive
        ("atal\ntunnel", ["SOL-ATS"]),  # whitespace inside an alias
        ("Road to Solang-Nala reopened", ["MNL-SOL"]),  # hyphen inside an alias
        ("Solang Nala and Solang both mentioned", ["MNL-SOL"]),  # de-duplicated
        ("Snow at Sissu; Kullu traffic normal", ["MANDI-KUL", "ATN-SIS"]),  # corridor order
        ("Traffic jam on NH44 near Panipat", ["DEL-CHD"]),
        ("Aut tunnel shut for repairs", ["MANDI-KUL"]),
        ("Keylong and Koksar get fresh snow", ["SIS-KEY"]),
        ("Mandir festival in town", []),  # "Mandi" must not match inside "Mandir"
        ("Autumn colours in the valley", []),  # "Aut" must not match inside "Autumn"
        ("Manalis", []),
        ("Shimla winter carnival on the Ridge", []),
        ("", []),
    ],
)
def test_match_segments(text, expected):
    assert match_segments(text) == expected


def test_district_segments_are_known():
    for seg_ids in DISTRICT_SEGMENTS.values():
        assert seg_ids and all(s in SEGMENT_BY_ID for s in seg_ids)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Heavy snowfall in Kullu district", ["KUL-MNL", "MNL-SOL", "SOL-ATS"]),
        ("Orange alert for Lahaul and Spiti", ["ATN-SIS", "SIS-KEY"]),
        ("LAHAUL & SPITI", ["ATN-SIS", "SIS-KEY"]),
        ("Lahul and Spiti", ["ATN-SIS", "SIS-KEY"]),
        ("Lahaul-Spiti", ["ATN-SIS", "SIS-KEY"]),
        ("Lahaul Spiti", ["ATN-SIS", "SIS-KEY"]),
        ("Mandi, Bilaspur", ["CHD-MANDI", "MANDI-KUL"]),  # deduped, corridor order
        ("Bilaspur", ["CHD-MANDI"]),
        ("Spiti, Kullu and Mandi", ["CHD-MANDI", "MANDI-KUL", "KUL-MNL", "MNL-SOL", "SOL-ATS"]),
        ("Lahaul", []),  # the district needs Spiti too; plain "Lahaul" is a segment alias
        ("Mandir", []),
        ("", []),
    ],
)
def test_match_districts(text, expected):
    assert match_districts(text) == expected


def test_ist_offset():
    assert datetime(2026, 12, 26, 20, 0, tzinfo=UTC).astimezone(IST).date().day == 27
