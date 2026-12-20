"""The Delhi → Manali → Atal Tunnel → Sissu/Keylong corridor, split into scored segments.

Segment ids are the join key across the whole system (signals, decisions, trip days, the web
map). Points are rough (lat, lon) endpoints, good enough for weather lookups and drawing.
"""

import re
from datetime import timedelta, timezone
from typing import TypedDict

# India Standard Time. A fixed offset (no DST since 1945) so no tzdata is needed in slim
# Docker/Lambda images. Use for "today" on the trip: now.astimezone(IST).date().
IST = timezone(timedelta(hours=5, minutes=30), "IST")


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


# Himachal districts (as named in IMD/SACHET alerts) → corridor segments they cover.
DISTRICT_SEGMENTS: dict[str, list[str]] = {
    "Kullu": ["KUL-MNL", "MNL-SOL", "SOL-ATS"],
    "Lahaul and Spiti": ["ATN-SIS", "SIS-KEY"],
    "Mandi": ["CHD-MANDI", "MANDI-KUL"],
    "Bilaspur": ["CHD-MANDI"],
}

_B, _E = r"(?<![0-9A-Za-z])", r"(?![0-9A-Za-z])"
_DISTRICT_PATTERNS: dict[str, re.Pattern[str]] = {
    "Kullu": re.compile(rf"{_B}kullu{_E}", re.IGNORECASE),
    # "Lahaul and Spiti", "Lahaul & Spiti", "Lahul and Spiti", "Lahaul-Spiti", "Lahaul Spiti"
    "Lahaul and Spiti": re.compile(
        rf"{_B}laha?ul\s*(?:(?:and|&)\s*|[-–]\s*)?spiti{_E}", re.IGNORECASE
    ),
    "Mandi": re.compile(rf"{_B}mandi{_E}", re.IGNORECASE),
    "Bilaspur": re.compile(rf"{_B}bilaspur{_E}", re.IGNORECASE),
}
_SEGMENT_ORDER = {seg["id"]: i for i, seg in enumerate(SEGMENTS)}


def match_districts(text: str) -> list[str]:
    """Return ids of segments covered by Himachal districts named in ``text``.

    Case-insensitive, word-boundary aware, de-duplicated, corridor order. Callers must check
    the text is about Himachal Pradesh: Bilaspur and "Mandi ..." towns exist in other states.
    """
    if not text:
        return []
    hits = {
        seg_id
        for district, pattern in _DISTRICT_PATTERNS.items()
        if pattern.search(text)
        for seg_id in DISTRICT_SEGMENTS[district]
    }
    return sorted(hits, key=_SEGMENT_ORDER.__getitem__)


# --- Places along the corridor, for checking what an itinerary really covers ---------------------
# Positions: a town is an integer k (Delhi 0 ... Keylong 8); segment i runs from position i to
# i + 1; a village between two towns is k + 0.5 and belongs to segment k.
# Atal Tunnel is one position (6): SOL-ATS arrives at it, ATN-SIS leaves it.
PLACE_POSITIONS: list[tuple[float, list[str]]] = [
    (0, ["Delhi", "New Delhi"]),
    (0.5, ["Ambala", "Panipat", "NH44"]),
    (1, ["Chandigarh"]),
    (1.5, ["Kiratpur", "Swarghat", "Bilaspur"]),
    (2, ["Mandi"]),
    (2.5, ["Pandoh", "Aut", "Aut tunnel"]),
    (3, ["Kullu", "Bhuntar"]),
    (3.5, ["Patlikuhal", "Naggar"]),
    (4, ["Manali"]),
    (4.5, ["Palchan"]),
    (5, ["Solang", "Solang Nala"]),
    (5.5, ["Dhundhi", "Marhi", "South Portal"]),
    (6, ["Atal Tunnel", "Rohtang Tunnel"]),
    (6.5, ["Lahaul", "North Portal"]),
    (7, ["Sissu"]),
    (7.5, ["Tandi", "Gramphu", "Koksar"]),
    (8, ["Keylong"]),
]
_PLACE_PATTERNS: list[tuple[float, re.Pattern[str]]] = [
    (pos, _alias_pattern(names)) for pos, names in PLACE_POSITIONS
]


def corridor_positions(text: str) -> set[float]:
    """Positions of the corridor places named in ``text`` (empty if none)."""
    return {pos for pos, pattern in _PLACE_PATTERNS if pattern.search(text or "")}


def _touching(position: float) -> list[int]:
    """Segments that start or end at a position: both sides of a town, the one road of a village."""
    if position != int(position):
        return [int(position)]
    return [i for i in (int(position) - 1, int(position)) if 0 <= i < len(SEGMENTS)]


def allowed_segment_ids(
    day: set[float], trip: set[float], proposed: list[str] | tuple[str, ...] = ()
) -> list[str]:
    """Segments a day may use, given the corridor places named that day and anywhere in the trip.

    Two or more places that day: every segment between the first and the last (so a drive past
    unnamed towns counts). One place: the roads in ``proposed`` that run in an unbroken chain to
    it ("Sissu snow day" from Manali, "back to Delhi"), cut back to a start that the trip names
    elsewhere; if none, just the road into it. None: nothing. Delhi alone has no road into it.
    """
    if not day:
        return []
    lo, hi = min(day), max(day)
    if lo != hi:
        return [SEGMENTS[i]["id"] for i in range(len(SEGMENTS)) if i + 1 > lo and i < hi]
    index = {seg["id"]: i for i, seg in enumerate(SEGMENTS)}
    wanted = {index[s] for s in proposed if s in index}
    arriving = int(hi) if hi != int(hi) else int(hi) - 1
    into = [SEGMENTS[arriving]["id"]] if 0 <= arriving < len(SEGMENTS) else []
    seed = next((i for i in _touching(hi) if i in wanted), None)
    if seed is None:
        return into
    a = b = seed
    while a - 1 in wanted:
        a -= 1
    while b + 1 in wanted:
        b += 1
    while a < b:  # trim the end farthest from the place until it is one the trip names
        far_low = abs(a - hi) > abs(b + 1 - hi)
        if float(a if far_low else b + 1) in trip:
            break
        a, b = (a + 1, b) if far_low else (a, b - 1)
    far = a if abs(a - hi) > abs(b + 1 - hi) else b + 1
    if float(far) not in trip and float(far) != hi:
        return into  # the road's other end is never named: only the road into the place
    return [SEGMENTS[i]["id"] for i in range(a, b + 1)]
