#!/usr/bin/env python3
"""Write the data files the web app is built from, so it can't drift from the Python code:

* web/src/data/corridor.json: segment ids, names and map points (shared/corridor.py)
* web/src/data/coverage.json: the corridors we watch and the places recognised on each stretch,
  derived from the segment names and aliases (the "Where we watch" panel)
* web/public/mock/*.json: API responses for mock mode (no VITE_API_URL), built from
  shared/fixtures and validated with the same pydantic models the API uses.

    python scripts/export_web_data.py          # rewrite the files
    python scripts/export_web_data.py --check  # exit 1 if they are out of date
"""

import json
import re
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import _common  # noqa: F401  (puts the repo root on sys.path)
from pydantic import TypeAdapter

from shared.corridor import SEGMENTS
from shared.schemas import Decision, Draft, RunRecord, Trip, TripDay
from shared.store import FIXTURES_DIR

WEB = Path(__file__).resolve().parents[1] / "web"


def _fixture(name: str, model: Any) -> Any:
    return TypeAdapter(model).validate_json((FIXTURES_DIR / name).read_bytes())


def build() -> dict[Path, Any]:
    trip: Trip = _fixture("trip.json", Trip)
    days: list[TripDay] = _fixture("trip_days.json", list[TripDay])
    decision: Decision = _fixture("decision.json", Decision)
    draft: Draft = _fixture("draft.json", Draft)
    draft = draft.model_copy(update={"created_at": decision.at})
    run = RunRecord(
        trip_id=trip.trip_id,
        at=decision.at,
        trigger="replay",
        items_in=4,
        items_kept=3,
        items_rejected=[{"title": "Best time to visit Manali in winter", "reason": "travel guide"}],
        articles_opened=1,
        signals_saved=4,
        bands=decision.bands,
        changed=True,
        alerted=True,
        plan_source="model_retry",
        plan_notes=["Model plan rejected: named Sissu, which is blocked."],
        draft_id=draft.draft_id,
        models=["us.amazon.nova-2-lite-v1:0", "us.amazon.nova-pro-v1:0"],
        tokens={"input": 5400, "output": 900},
        duration_ms=23500,
    )
    older = decision.model_copy(
        update={
            "at": decision.at - timedelta(hours=6),
            "bands": dict.fromkeys(decision.bands, "green"),
            "segment_risks": dict.fromkeys(decision.segment_risks, 0.0),
            "changed": False,
            "alert_text": None,
            "plan_b": None,
            "why": [],
        }
    )
    older_run = RunRecord.model_validate(
        run.model_dump()
        | {
            "at": older.at,
            "trigger": "news",
            "items_in": 2,
            "items_kept": 0,
            "items_rejected": [
                {"title": "Manali hotels offer winter discounts", "reason": "promotion"},
                {"title": "Delhi smog levels this week", "reason": "not about the corridor"},
            ],
            "articles_opened": 0,
            "signals_saved": 0,
            "bands": older.bands,
            "changed": False,
            "alerted": False,
            "plan_source": None,
            "draft_id": None,
            "tokens": {"input": 1500, "output": 160},
            "models": ["us.amazon.nova-2-lite-v1:0"],
            "duration_ms": 6100,
        }
    )
    dump = lambda m: m.model_dump(mode="json")  # noqa: E731
    entries = [
        {"kind": "run", **dump(run)},
        {"kind": "decision", **dump(decision)},
        {"kind": "draft", "at": draft.created_at.isoformat(), **dump(draft)},
        {"kind": "run", **dump(older_run)},
        {"kind": "decision", **dump(older)},
    ]
    files = {
        Path("src/data/corridor.json"): [
            {"id": s["id"], "name": s["name"], "points": s["points"]} for s in SEGMENTS
        ],
        Path("src/data/coverage.json"): coverage_data(),
        Path("public/mock/trip.json"): {
            "trip": dump(trip),
            "days": [dump(d) for d in days],
            "latest_decision": dump(decision),
        },
        Path("public/mock/timeline.json"): {
            "trip_id": trip.trip_id,
            "entries": entries,
            "decisions": [dump(decision), dump(older)],
            "drafts": [dump(draft)],
        },
        Path("public/mock/parse.json"): {
            "label": "Delhi to Manali, 26-29 Dec",
            "vehicle": None,
            "coverage": "full",
            "places": ["Delhi", "Manali", "Sissu", "Solang"],
            "days": [
                {
                    "date": d.date.isoformat(),
                    "places": [],
                    "note": None,
                    "segment_ids": d.segment_ids,
                    "activity": d.activity,
                }
                for d in days
            ],
        },
    }
    return {path: json.loads(render(data)) for path, data in files.items()}  # tuples -> lists


# One entry per corridor the product watches. Today every segment is one corridor; a second one
# is a new entry here (with its own segment ids) and the web shows it as another group.
CORRIDORS = [
    {"id": "delhi-lahaul", "name": "Delhi → Manali → Atal Tunnel → Lahaul", "segments": None}
]


def _ends(name: str) -> tuple[str, str]:
    """ "Atal Tunnel (N) → Sissu" -> ("Atal Tunnel", "Sissu")."""
    start, end = (re.sub(r"\s*\([^)]*\)", "", p).strip() for p in name.split("→"))
    return start, end


def coverage_data() -> list[dict]:
    """The recognised places per stretch, in driving order, each place listed once.

    A stretch lists its start, its aliases (towns and villages on the way) and its end. A name
    already listed, or one that only extends a listed name ("Solang Nala" after "Solang"), is
    skipped, and so are road numbers like NH44.
    """
    out = []
    for corridor in CORRIDORS:
        wanted = corridor["segments"]
        stretches, seen = [], []

        for seg in SEGMENTS:
            if wanted is not None and seg["id"] not in wanted:
                continue
            start, end = _ends(seg["name"])
            names = [start, *seg["aliases"], end]
            places = []
            for place in [n for n in names if n.casefold() != end.casefold()] + [end]:
                low = place.casefold()
                if re.fullmatch(r"NH\d+", place) or any(
                    low == s or low.startswith(s + " ") for s in seen
                ):
                    continue
                seen.append(place.casefold())
                places.append(place)
            stretches.append({"id": seg["id"], "name": seg["name"], "places": places})
        out.append(
            {
                "id": corridor["id"],
                "name": corridor["name"],
                "stretches": stretches,
                "places": [p for s in stretches for p in s["places"]],
            }
        )
    return out


def render(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    check = "--check" in argv
    stale = []
    for rel, data in build().items():
        path = WEB / rel
        text = render(data)
        if path.exists() and json.loads(path.read_text(encoding="utf-8")) == data:
            continue
        stale.append(str(rel))
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    if stale:
        print(("out of date: " if check else "wrote: ") + ", ".join(stale))
    return 1 if (check and stale) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
