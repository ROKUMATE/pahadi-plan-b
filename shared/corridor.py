"""The Delhi → Manali → Atal Tunnel → Sissu/Keylong corridor, split into scored segments.

Segment ids are the join key across the whole system (signals, decisions, trip days, the web
map). Points are rough (lat, lon) endpoints, good enough for weather lookups and drawing.
"""

import re
from typing import TypedDict


class Segment(TypedDict):
    id: str
    name: str
    points: list[tuple[float, float]]
    aliases: list[str]


SEGMENTS: list[Segment] = [
    {
        "id": "DEL-CHD",
        "name": "Delhi → Chandigarh",
        "points": [(28.61, 77.21), (30.73, 76.78)],
        "aliases": ["NH44", "Ambala", "Panipat"],
    },
    {
        "id": "CHD-MANDI",
        "name": "Chandigarh → Mandi",
        "points": [(31.24, 76.50), (31.71, 76.93)],
        "aliases": ["Kiratpur", "Swarghat", "Bilaspur", "Mandi"],
    },
    {
        "id": "MANDI-KUL",
        "name": "Mandi → Kullu",
        "points": [(31.71, 76.93), (31.96, 77.11)],
        "aliases": ["Pandoh", "Aut", "Aut tunnel", "Bhuntar", "Kullu"],
    },
    {
        "id": "KUL-MNL",
        "name": "Kullu → Manali",
        "points": [(31.96, 77.11), (32.24, 77.19)],
        "aliases": ["Patlikuhal", "Naggar", "Manali"],
    },
    {
        "id": "MNL-SOL",
        "name": "Manali → Solang Nala",
        "points": [(32.24, 77.19), (32.32, 77.15)],
        "aliases": ["Solang", "Solang Nala", "Palchan"],
    },
    {
        "id": "SOL-ATS",
        "name": "Solang → Atal Tunnel (S)",
        "points": [(32.32, 77.15), (32.37, 77.17)],
        "aliases": ["Dhundhi", "Atal Tunnel", "South Portal", "Marhi"],
    },
    {
        "id": "ATN-SIS",
        "name": "Atal Tunnel (N) → Sissu",
        "points": [(32.40, 77.15), (32.48, 77.12)],
        "aliases": ["North Portal", "Sissu", "Lahaul"],
    },
    {
        "id": "SIS-KEY",
        "name": "Sissu → Keylong",
        "points": [(32.48, 77.12), (32.57, 77.03)],
        "aliases": ["Keylong", "Tandi", "Gramphu", "Koksar"],
    },
]

SEGMENT_BY_ID: dict[str, Segment] = {seg["id"]: seg for seg in SEGMENTS}


def _alias_pattern(aliases: list[str]) -> re.Pattern[str]:
    # Longest alias first so "Aut tunnel" wins over "Aut" (both map to the same segment anyway).
    # Spaces inside an alias match any run of whitespace or hyphens ("Solang-Nala", "Atal\nTunnel").
    parts = [
        r"[\s\-]+".join(re.escape(word) for word in alias.split())
        for alias in sorted(aliases, key=len, reverse=True)
    ]
    # Alphanumeric lookarounds instead of \b so "Mandir" doesn't hit "Mandi", "Autumn" not "Aut".
    return re.compile(rf"(?<![0-9A-Za-z])(?:{'|'.join(parts)})(?![0-9A-Za-z])", re.IGNORECASE)


_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (seg["id"], _alias_pattern(seg["aliases"])) for seg in SEGMENTS
]


def match_segments(text: str) -> list[str]:
    """Return ids of segments whose aliases appear in ``text``.

    Case-insensitive and word-boundary aware. Result is de-duplicated and in corridor order
    (Delhi first), regardless of where the aliases appear in the text.
    """
    if not text:
        return []
    return [seg_id for seg_id, pattern in _PATTERNS if pattern.search(text)]
