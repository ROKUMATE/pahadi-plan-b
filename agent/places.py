"""Which place names an alert may use, and a check for plans that wander off the corridor.

ALLOWED_PLACES: segment endpoints, aliases and district names from shared.corridor.
OFF_CORRIDOR_PLACES: well-known places near the route that a model might suggest as a detour or
alternative stay but that are not on it (or, like Rohtang Pass and Gulaba, are the old road the
Atal Tunnel replaces). A plan naming one of them is rejected. Unlisted places pass: this is a
deny-list guard against the likely mistakes, not a full gazetteer.
"""

import re
from collections.abc import Iterable

from shared.corridor import DISTRICT_SEGMENTS, SEGMENTS


def _endpoints(name: str) -> list[str]:
    """'Atal Tunnel (N) → Sissu' -> ['Atal Tunnel', 'Sissu']."""
    return [re.sub(r"\s*\([^)]*\)", "", part).strip() for part in name.split("→")]


ALLOWED_PLACES: list[str] = sorted(
    {p for seg in SEGMENTS for p in _endpoints(seg["name"])}
    | {a for seg in SEGMENTS for a in seg["aliases"] if a != "NH44"}
    | set(DISTRICT_SEGMENTS)
)

OFF_CORRIDOR_PLACES: list[str] = [
    "Shimla",
    "Kufri",
    "Narkanda",
    "Solan",
    "Kasauli",
    "Parwanoo",
    "Kasol",
    "Manikaran",
    "Tosh",
    "Malana",
    "Jibhi",
    "Tirthan",
    "Shoja",
    "Rohtang",
    "Gulaba",
    "Kothi",
    "Spiti",
    "Kaza",
    "Chandratal",
    "Batal",
    "Jispa",
    "Darcha",
    "Sarchu",
    "Baralacha",
    "Leh",
    "Kinnaur",
    "Sangla",
    "Chitkul",
    "Kalpa",
    "Chamba",
    "Dalhousie",
    "Kangra",
    "Dharamshala",
    "Dharamsala",
    "McLeod Ganj",
    "Palampur",
    "Bir",
    "Billing",
    "Hamirpur",
    "Una",
    "Amritsar",
    "Ludhiana",
    "Jalandhar",
    "Mussoorie",
    "Rishikesh",
]

# "Lahaul and Spiti" is allowed even though bare "Spiti" (the valley, via Kaza) is not.
_ALLOWED_PHRASES = re.compile(r"laha?ul\s*(?:and|&|[-–])?\s*spiti", re.IGNORECASE)
_OFF_CORRIDOR = re.compile(
    r"(?<![A-Za-z])("
    + "|".join(re.escape(p) for p in sorted(OFF_CORRIDOR_PLACES, key=len, reverse=True))
    + r")(?![A-Za-z])"
)  # case-sensitive on purpose: "Billing" the town, not hotel billing


def off_corridor_places(text: str) -> list[str]:
    """Off-corridor place names mentioned in ``text``, deduplicated, in order of appearance."""
    return list(dict.fromkeys(_OFF_CORRIDOR.findall(_ALLOWED_PHRASES.sub(" ", text))))


# --- Which corridor places a plan may name -------------------------------------------------------
# A linear corridor: you reach a place by driving the segment that first contains it (counting
# from Delhi). A plan may name a place only if every segment up to and including that one is green
# in this decision, or the place is where the family is told to wait (the day's safe stop). Delhi,
# where the corridor starts, is always fine.

_NEVER_A_PLACE = {"NH44"}


def _place_pattern(name: str) -> re.Pattern[str]:
    words = r"[\s\-]+".join(re.escape(w) for w in name.split())
    return re.compile(rf"(?<![0-9A-Za-z]){words}(?![0-9A-Za-z])", re.IGNORECASE)


def _approach_segments() -> dict[str, str]:
    approach: dict[str, str] = {}
    for seg in SEGMENTS:
        for place in _endpoints(seg["name"]) + seg["aliases"]:
            if place not in _NEVER_A_PLACE and place != "Delhi":
                approach.setdefault(place, seg["id"])
    return approach


APPROACH: dict[str, str] = _approach_segments()  # place -> segment you drive to get there
_PLACE_PATTERNS = {place: _place_pattern(place) for place in APPROACH}


def reachable_places(bands: dict[str, str], safe_stops: Iterable[str] = ()) -> list[str]:
    """Places a plan may name: reached before the first amber/red segment, or a safe stop.

    The corridor is a single road, so a place behind a bad segment is as unreachable as the
    bad segment itself, even when its own segment is green (Keylong behind a closed Sissu road).
    """
    order = {seg["id"]: i for i, seg in enumerate(SEGMENTS)}
    first_bad = min((order[s] for s, band in bands.items() if band != "green"), default=len(order))
    stops = set(safe_stops)
    return ["Delhi"] + [
        place for place, seg in APPROACH.items() if order[seg] < first_bad or place in stops
    ]


def unreachable_mentions(
    text: str, bands: dict[str, str], safe_stops: Iterable[str] = ()
) -> list[str]:
    """Corridor places in ``text`` that can only be reached over an amber or red segment."""
    ok = set(reachable_places(bands, safe_stops))
    return [
        place
        for place, pattern in _PLACE_PATTERNS.items()
        if place not in ok and pattern.search(text)
    ]


def mask_unreachable(
    text: str,
    bands: dict[str, str],
    safe_stops: Iterable[str] = (),
    token: str = "[affected place]",
) -> str:
    """``text`` with every place that is only reachable over trouble replaced by ``token``.

    Used on a day's planned activity ("Snow day at Sissu ...") before the planner sees it, so
    the model is not handed the very names its plan is forbidden to use.
    """
    ok = set(reachable_places(bands, safe_stops))
    for place in sorted(_PLACE_PATTERNS, key=len, reverse=True):  # "Solang Nala" before "Solang"
        if place not in ok:
            text = _PLACE_PATTERNS[place].sub(token, text)
    return text


def trouble_word(place: str, bands: dict[str, str]) -> str:
    """'blocked' if a red segment lies on the way to ``place``, else 'affected'."""
    stop_at = next((i for i, seg in enumerate(SEGMENTS) if seg["id"] == APPROACH.get(place)), -1)
    reds = (bands.get(seg["id"]) == "red" for seg in SEGMENTS[: stop_at + 1])
    return "blocked" if any(reds) else "affected"
