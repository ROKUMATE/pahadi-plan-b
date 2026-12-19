"""Which place names an alert may use, and a check for plans that wander off the corridor.

ALLOWED_PLACES: segment endpoints, aliases and district names from shared.corridor.
OFF_CORRIDOR_PLACES: well-known places near the route that a model might suggest as a detour or
alternative stay but that are not on it (or, like Rohtang Pass and Gulaba, are the old road the
Atal Tunnel replaces). A plan naming one of them is rejected. Unlisted places pass: this is a
deny-list guard against the likely mistakes, not a full gazetteer.
"""

import re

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
