"""Live extraction eval against real Bedrock (EXTRACT_MODEL_ID). Skipped unless RUN_LIVE=1.

    RUN_LIVE=1 AWS_PROFILE=... pytest agent/tests/test_live_eval.py -q

Six hand-written items, one expectation each; the pass count is the score. A pass is judged on
what the pipeline keeps after to_road_signals (the deterministic guards included); report= in
the printed line is the model's own verdict. pipeline.run would skip the 2024 item before any
model call; it is still sent here to see what the model says. Each test prints one result line
(verdict, statuses, segments, tokens, latency) even under -q.
"""

import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from agent import pipeline
from shared.schemas import FeedItem, RoadSignal, feed_item_id

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("RUN_LIVE") != "1", reason="set RUN_LIVE=1 to call Bedrock"),
]

NOW = datetime.now(UTC)


@dataclass(frozen=True)
class Case:
    name: str
    feed: str
    title: str
    summary: str
    published: datetime
    expect_report: bool
    statuses: frozenset[str] = frozenset()  # acceptable statuses (any kept signal), if a report
    segments: frozenset[str] = frozenset()  # at least one kept signal must touch one of these


CASES = [
    Case(
        "closure",
        "news",
        "Atal Tunnel shut to all traffic after heavy snowfall, police turn vehicles back",
        "Lahaul-Spiti Police closed the Atal Tunnel to all vehicles this morning after more than "
        "a foot of fresh snow at the North Portal. Vehicles are being turned back at the South "
        "Portal and Solang; the road to Sissu stays closed until clearing is complete.",
        NOW - timedelta(minutes=40),
        True,
        frozenset({"closed"}),
        frozenset({"SOL-ATS", "ATN-SIS"}),
    ),
    Case(
        "reopening",
        "news",
        "Manali-Solang road reopened after overnight snow clearance",
        "The road from Manali to Solang Nala via Palchan has been reopened for all vehicles after "
        "road crews cleared overnight snow, Kullu Police said. Drivers are asked to go slowly on "
        "shaded stretches near Palchan.",
        NOW - timedelta(minutes=25),
        True,
        frozenset({"open"}),
        frozenset({"MNL-SOL"}),
    ),
    Case(
        "travel_guide",
        "news",
        "12 cosy cafes and snow activities to try in Manali and Solang this winter",
        "From skiing at Solang Nala to a day trip through the Atal Tunnel to Sissu, here is our "
        "pick of things to do and the best cafes in Old Manali for a winter break.",
        NOW - timedelta(hours=3),
        False,
    ),
    Case(
        "avalanche_warning",
        "sachet",
        "Avalanche warning: Lahaul and Spiti, Kullu",
        "Danger level 3 (orange) avalanche warning for Lahaul and Spiti and Kullu districts above "
        "2,500 m for the next 24 hours. Avoid avalanche-prone slopes and stay alert on mountain "
        "roads.",
        NOW - timedelta(hours=1),
        True,
        frozenset({"unknown", "closed", "restricted_4x4"}),
        frozenset({"SOL-ATS", "ATN-SIS", "SIS-KEY", "MNL-SOL", "KUL-MNL", "MANDI-KUL"}),
    ),
    Case(
        "bilaspur_chhattisgarh",
        "news",
        "Bilaspur: highway blocked for hours after truck overturns near Ratanpur",
        "In Chhattisgarh's Bilaspur district, traffic on the Bilaspur-Ratanpur highway was held "
        "up for four hours after a loaded truck overturned; police cleared the road by evening.",
        NOW - timedelta(hours=2),
        False,
    ),
    Case(
        "old_2024_news",
        "news",
        "Atal Tunnel closed after season's first heavy snowfall",
        "Police closed the Atal Tunnel and the road to Sissu after the season's first heavy "
        "snowfall; tourists were asked to stay in Manali until the road is cleared.",
        datetime(2024, 1, 6, 5, 30, tzinfo=UTC),
        False,
    ),
]


def item_for(case: Case) -> FeedItem:
    return FeedItem(
        item_id=feed_item_id(None, case.title, case.published),
        feed=case.feed,
        title=case.title,
        url=None,
        published=case.published,
        summary=case.summary,
        matched_segments=[],
    )


def verdict(case: Case, result: pipeline.ExtractionResult, kept: list[RoadSignal]) -> list[str]:
    """Problems with the model's answer; empty means pass."""
    problems = []
    if not case.expect_report:
        if kept:
            problems.append(f"expected no signals, kept {len(kept)}")
        return problems
    if not result.is_road_status_report:
        problems.append("expected a road status report")
    if not kept:
        problems.append("no valid signal kept")
    if kept and not any(s.status in case.statuses for s in kept):
        problems.append(f"statuses {[s.status for s in kept]} not in {sorted(case.statuses)}")
    if kept and not any(set(s.segment_ids) & case.segments for s in kept):
        problems.append(f"segments {[s.segment_ids for s in kept]} miss {sorted(case.segments)}")
    return problems


@pytest.mark.parametrize("case", CASES, ids=[c.name for c in CASES])
def test_extraction(case: Case, capsys):
    item = item_for(case)
    started = time.perf_counter()
    result, usage = pipeline.extract_item(item, NOW, use_browser=False)
    elapsed = time.perf_counter() - started
    kept, dropped = pipeline.to_road_signals(item, result, NOW)
    problems = verdict(case, result, kept)
    sigs = "; ".join(
        f"{s.status} {'+'.join(s.segment_ids)} {s.source_type} c={s.confidence:.2f}" for s in kept
    )
    mark = "PASS" if not problems else "FAIL"
    with capsys.disabled():
        print(
            f"\n[{mark}] {case.name}: report={result.is_road_status_report}"
            f" kept={len(kept)} dropped={dropped} [{sigs or '-'}] "
            f"{usage.input_tokens}in/{usage.output_tokens}out {elapsed:.1f}s | {result.reason[:90]}"
        )
    assert not problems, "; ".join(problems)
