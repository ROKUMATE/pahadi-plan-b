"""Offline pipeline tests: fake extract/plan functions, LocalStore in tmp_path, fixed clock.

The fixture trip is shifted so day 1 is 2026-12-19 (IST); day 2 (Sun 20 Dec) drives
MNL-SOL, SOL-ATS, ATN-SIS, which is where the test closures land.
"""

from datetime import UTC, date, datetime, timedelta

import pytest

from agent import pipeline as p
from agent.places import ALLOWED_PLACES, OFF_CORRIDOR_PLACES, off_corridor_places
from shared.schemas import AgentPayload, FeedItem, WeatherSnapshot, feed_item_id
from shared.store import LocalStore

NOW = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)  # 15:30 IST
TRIP_ID = "fam-manali-dec26"


def item(title: str, feed: str = "news", minutes_ago: int = 10, summary: str | None = "x"):
    published = NOW - timedelta(minutes=minutes_ago)
    url = None if feed == "replay" else f"https://example.com/{abs(hash(title))}"
    return FeedItem(
        item_id=feed_item_id(url, title, published),
        feed=feed,
        title=title,
        url=url,
        published=published,
        summary=summary,
        matched_segments=["ATN-SIS"],
    )


def sig(segs, status="closed", source_type="police", reported_at="", confidence=0.9):
    return p.ExtractedSignal(
        segment_ids=segs,
        status=status,
        reported_at=reported_at,
        source="Lahaul-Spiti Police",
        source_type=source_type,
        evidence="Police closed the road to Sissu.",
        confidence=confidence,
    )


class FakeExtract:
    """Returns a canned ExtractionResult per title (default: not a report)."""

    def __init__(self, results: dict[str, p.ExtractionResult] | None = None, fail: set = ()):
        self.results, self.fail, self.calls = results or {}, set(fail), []

    def __call__(self, it: FeedItem, now: datetime, use_browser: bool):
        self.calls.append(it)
        if it.title in self.fail:
            raise RuntimeError(f"model error on {it.title}")
        result = self.results.get(
            it.title, p.ExtractionResult(is_road_status_report=False, reason="travel guide")
        )
        return result, p.Usage("us.amazon.nova-2-lite-v1:0", 1, 1000, 100, 0.5)


GOOD_PLAN = p.AlertPlan(
    alert_text="Sun 20 Dec, Atal Tunnel (N) → Sissu: police report the road is closed.",
    plan_b="Stay in Manali on Sunday and visit Solang Nala instead. Follow police instructions.",
    hotel_request="Please move our Sissu day trip booking from 20 Dec to 21 Dec. Thank you.",
)


class FakePlan:
    def __init__(self, *plans: p.AlertPlan | Exception):
        self.plans, self.calls = list(plans) or [GOOD_PLAN], []

    def __call__(self, context: dict, feedback: str | None):
        self.calls.append((context, feedback))
        plan = self.plans[min(len(self.calls), len(self.plans)) - 1]
        if isinstance(plan, Exception):
            raise plan
        return plan, p.Usage("us.amazon.nova-pro-v1:0", 1, 2000, 200, 1.5)


class Recorder:
    def __init__(self, fail: bool = False) -> None:
        self.fail, self.alerts = fail, []

    def alert(self, trip, decision, draft) -> None:
        if self.fail:
            raise RuntimeError("telegram down")
        self.alerts.append((trip, decision, draft))


@pytest.fixture
def store(tmp_path):
    return LocalStore(tmp_path, demo_dates=True, today=date(2026, 12, 19))


CLOSURE = "Road to Sissu closed after heavy snow"
CLOSURE_RESULT = p.ExtractionResult(
    is_road_status_report=True, reason="police closure", signals=[sig(["ATN-SIS"])]
)


def run(store, items, extract=None, plan=None, notifier=None, now=NOW):
    payload = AgentPayload(trip_id=TRIP_ID, new_items=items)
    return p.run(
        payload,
        store,
        notifier or Recorder(),
        now,
        extract=extract or FakeExtract({CLOSURE: CLOSURE_RESULT}),
        plan=plan or FakePlan(),
    )


# --- the main flows ----------------------------------------------------------------------------


def test_travel_article_is_dropped(store):
    plan, notifier = FakePlan(), Recorder()
    report = run(store, [item("10 best things to do in Manali")], plan=plan, notifier=notifier)
    assert report.items_kept == 0 and report.signals_saved == 0
    assert set(report.bands.values()) == {"green"}
    assert plan.calls == [] and notifier.alerts == [] and report.alerted is False
    assert report.items[0].is_report is False and report.items[0].reason == "travel guide"
    assert store.latest_decision(TRIP_ID) is not None  # stored for the timeline anyway


def test_closure_goes_red_and_alerts_with_draft(store, monkeypatch):
    monkeypatch.setenv("DEMO_HOTEL_EMAIL", "frontdesk@example.org")
    notifier = Recorder()
    report = run(store, [item(CLOSURE)], notifier=notifier)

    assert report.signals_saved == 1 and report.items_kept == 1
    assert report.bands["ATN-SIS"] == "red" and report.changed and report.alerted
    assert report.plan_source == "model"
    (trip, decision, draft), *_ = notifier.alerts
    assert decision.alert_text == GOOD_PLAN.alert_text and decision.plan_b == GOOD_PLAN.plan_b
    assert draft is not None and draft.status == "PENDING" and draft.to == "frontdesk@example.org"
    assert draft.body == GOOD_PLAN.hotel_request and len(draft.draft_id) == 12
    assert store.get_draft(TRIP_ID, draft.draft_id) == draft
    assert store.latest_decision(TRIP_ID).alert_text == GOOD_PLAN.alert_text
    (stored,) = store.signals_for_segments(["ATN-SIS"], NOW - timedelta(hours=1))
    assert stored.source_type == "police" and stored.fetched_at == NOW


def test_same_payload_twice_second_run_is_quiet(store):
    plan, notifier = FakePlan(), Recorder()
    items = [item(CLOSURE)]
    first = run(store, items, plan=plan, notifier=notifier)
    second = run(store, items, plan=plan, notifier=notifier, now=NOW + timedelta(minutes=15))
    assert first.alerted and not second.changed and not second.alerted
    assert second.bands == first.bands
    assert len(plan.calls) == 1 and len(notifier.alerts) == 1
    assert len(store.state["decisions"][TRIP_ID]) == 2  # unchanged runs still go on the timeline


def test_invalid_segment_ids_are_dropped(store):
    result = p.ExtractionResult(
        is_road_status_report=True,
        reason="r",
        signals=[sig(["atn-sis "]), sig(["ROHTANG"]), sig(["ATN-SIS", "XX-YY"]), sig([])],
    )
    report = run(store, [item(CLOSURE)], extract=FakeExtract({CLOSURE: result}))
    assert report.signals_saved == 1 and report.signals_dropped == 3
    (kept,) = store.signals_for_segments(["ATN-SIS"], NOW - timedelta(hours=1))
    assert kept.segment_ids == ["ATN-SIS"]  # normalized


def test_weather_in_payload_is_saved(store):
    wx = WeatherSnapshot(
        segment_id="ATN-SIS",
        fetched_at=NOW,
        snowfall_cm_next_12h=1.0,
        snowfall_cm_next_24h=2.0,
        min_temp_c_next_12h=-9.0,
    )
    p.run(AgentPayload(trip_id=TRIP_ID, new_items=[], weather=[wx]), store, Recorder(), NOW)
    assert store.latest_weather(["ATN-SIS"]) == {"ATN-SIS": wx}


def test_unknown_trip_makes_no_model_calls(store):
    extract = FakeExtract()
    report = p.run(
        AgentPayload(trip_id="nope", new_items=[item("x")]), store, Recorder(), NOW, extract=extract
    )
    assert report.errors == ["unknown trip 'nope'"] and extract.calls == []


# --- extraction guards -------------------------------------------------------------------------


def test_at_most_ten_items_official_first(store):
    items = [item(f"news {n}", minutes_ago=n) for n in range(12)]
    items.append(item("sachet warning", feed="sachet", minutes_ago=300))
    extract = FakeExtract()
    report = run(store, items, extract=extract)
    assert report.items_in == 13 and report.items_considered == 10
    assert extract.calls[0].feed == "sachet"
    assert [c.title for c in extract.calls[1:4]] == ["news 0", "news 1", "news 2"]  # newest first


@pytest.mark.parametrize(
    ("feed", "model_type", "expected"),
    [
        ("sachet", "news", "sachet"),
        ("imd", "police", "imd"),
        ("news", "sachet", "news"),
        ("news", "police", "police"),
        ("replay", "imd", "news"),
    ],
)
def test_source_type_comes_from_the_feed(feed, model_type, expected):
    it = item("x", feed=feed)
    result = p.ExtractionResult(
        is_road_status_report=True, reason="r", signals=[sig(["ATN-SIS"], source_type=model_type)]
    )
    (signal,), _ = p.to_road_signals(it, result, NOW)
    assert signal.source_type == expected


@pytest.mark.parametrize(
    ("raw", "use_published"),
    [
        ("", True),
        ("not a date", True),
        ("2026-12-19T14:00:00", True),  # naive
        ("2026-12-19T18:30:00+05:30", True),  # 3 h in the future
        ("2026-12-19T14:45:00+05:30", False),  # 45 min ago: trusted
    ],
)
def test_reported_at_falls_back_to_published(raw, use_published):
    it = item("x", minutes_ago=30)
    result = p.ExtractionResult(
        is_road_status_report=True, reason="r", signals=[sig(["ATN-SIS"], reported_at=raw)]
    )
    (signal,), _ = p.to_road_signals(it, result, NOW)
    expected = it.published if use_published else datetime.fromisoformat(raw)
    assert signal.reported_at == expected


def test_evidence_is_one_line_and_confidence_snapped():
    raw = sig(["ATN-SIS"], confidence=1.7).model_copy(
        update={"evidence": "line one\nline two " + "word " * 80}
    )
    result = p.ExtractionResult(is_road_status_report=True, reason="r", signals=[raw])
    (signal,), _ = p.to_road_signals(item("x"), result, NOW)
    assert "\n" not in signal.evidence and len(signal.evidence) <= 200
    assert signal.confidence == 0.9


@pytest.mark.parametrize(
    ("raw", "snapped"),
    [(0.0, 0.5), (0.55, 0.5), (0.6, 0.7), (0.75, 0.7), (0.8, 0.9), (0.85, 0.9), (1.0, 0.9)],
)
def test_snap_confidence(raw, snapped):
    assert p.snap_confidence(raw) == snapped


@pytest.mark.parametrize(
    ("minutes", "text"),
    [
        (0, "just now"),
        (12, "12 min ago"),
        (59, "59 min ago"),
        (90, "2 h ago"),
        (3000, "2 days ago"),
    ],
)
def test_ago(minutes, text):
    assert p.ago(NOW - timedelta(minutes=minutes), NOW) == text


def test_extract_failure_is_recorded_and_other_items_continue(store):
    extract = FakeExtract({CLOSURE: CLOSURE_RESULT}, fail={"broken item"})
    report = run(store, [item("broken item", minutes_ago=1), item(CLOSURE)], extract=extract)
    assert any("model error on broken item" in e for e in report.errors)
    assert report.signals_saved == 1 and report.alerted
    assert [o.is_report for o in report.items] == [None, True]


# --- plan guard --------------------------------------------------------------------------------


def test_plan_retry_fixes_off_corridor_place(store):
    bad = GOOD_PLAN.model_copy(update={"plan_b": "Go to Kasol and Manikaran instead."})
    plan = FakePlan(bad, GOOD_PLAN)
    report = run(store, [item(CLOSURE)], plan=plan)
    assert report.plan_source == "model_retry" and len(plan.calls) == 2
    assert plan.calls[0][1] is None and "Kasol, Manikaran" in plan.calls[1][1]
    assert report.plan_b == GOOD_PLAN.plan_b


def test_plan_falls_back_to_template_after_two_failures(store):
    too_long = GOOD_PLAN.model_copy(update={"alert_text": "x" * 401})
    plan, notifier = FakePlan(too_long, RuntimeError("throttled")), Recorder()
    report = run(store, [item(CLOSURE)], plan=plan, notifier=notifier)
    assert report.plan_source == "fallback" and report.alerted
    (_, decision, draft) = notifier.alerts[0]
    assert decision.alert_text == (
        "Sun 20 Dec, Atal Tunnel (N) → Sissu: reported closed (Lahaul-Spiti Police, 10 min ago). "
        "Your plan for that day (“Snow day at Sissu via the Atal Tunnel, back to Manali by "
        "evening”) may need to change. Advisory only; follow police instructions."
    )
    assert p.check_plan(p.AlertPlan(alert_text=decision.alert_text, plan_b=decision.plan_b)) == []
    assert "Wait in Solang" in decision.plan_b
    # the model failed twice: the record says why, and that the template was used
    assert report.plan_notes[-1] == "Used the safe template instead."
    assert report.plan_notes[0] == "Model plan rejected: alert was over 400 characters."
    assert report.plan_notes[1] == "Retry failed: RuntimeError."
    # the hotel draft is a rule (Sunday is a future red day); the template words it
    assert draft is not None and report.draft_id == draft.draft_id
    assert draft.body.startswith("Hello,") and "Sun 20 Dec" in draft.body


def _amber_solang(store):
    trip, days = store.get_trip(TRIP_ID), store.get_trip_days(TRIP_ID)
    decision = p.assess_trip(trip, days, [], [], NOW).model_copy(
        update={
            "bands": {**dict.fromkeys(p.SEGMENT_BY_ID, "green"), "SOL-ATS": "amber"},
            "segment_risks": {**dict.fromkeys(p.SEGMENT_BY_ID, 0.0), "SOL-ATS": 0.45},
            "why": ["SOL-ATS: one_way (police, 1.0h old, conf 0.7)"],
        }
    )
    return trip, days, decision


def test_fallback_plan_uses_first_bad_segment_of_the_worst_day(store):
    trip, days, decision = _amber_solang(store)
    one_way = p.to_road_signals(
        item("x", minutes_ago=60),
        p.ExtractionResult(
            is_road_status_report=True, reason="r", signals=[sig(["SOL-ATS"], "one_way")]
        ),
        NOW,
    )[0]
    plan = p.fallback_plan(trip, days, decision, NOW, one_way)
    assert plan.alert_text == (
        "Sun 20 Dec, Solang → Atal Tunnel (S): reported one-way traffic only (Lahaul-Spiti "
        "Police, 1 h ago). Your plan for that day (“Snow day at Sissu via the Atal Tunnel, back "
        "to Manali by evening”) may need to change. Advisory only; follow police instructions."
    )
    assert plan.plan_b.startswith("Wait in Solang for now and keep Sunday's plan on hold.")
    assert "Wait in Solang" in plan.plan_b and plan.hotel_request is None
    assert p.check_plan(plan, decision.bands, p.safe_stops(days, decision, NOW)) == []


@pytest.mark.parametrize("status", ["closed", "restricted_4x4", "one_way", "open", "unknown"])
@pytest.mark.parametrize("source", ["Kullu Police", "IMD", "2WD drivers' forum"])
def test_fallback_template_always_passes_the_style_check(store, status, source):
    trip, days, decision = _amber_solang(store)
    raw = sig(["SOL-ATS"], status).model_copy(update={"source": source})
    signals = p.to_road_signals(
        item("x"), p.ExtractionResult(is_road_status_report=True, reason="r", signals=[raw]), NOW
    )[0]
    plan = p.fallback_plan(trip, days, decision, NOW, signals)
    assert p.check_plan(plan) == [], plan.alert_text


def test_fallback_template_weather_only(store):
    trip, days, decision = _amber_solang(store)
    wx = WeatherSnapshot(
        segment_id="SOL-ATS",
        fetched_at=NOW,
        snowfall_cm_next_12h=18.0,
        snowfall_cm_next_24h=25.0,
        min_temp_c_next_12h=-8.0,
    )
    plan = p.fallback_plan(trip, days, decision, NOW, [], [wx])
    assert "18 cm of snow forecast in the next 12 h" in plan.alert_text
    assert p.check_plan(plan) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Road is restricted_4x4 near SOL-ATS",
            "internal codes or numbers (SOL-ATS, restricted_4x4)",
        ),
        ("Traffic one_way, confidence 0.9", "internal codes or numbers (confidence, one_way)"),
        ("Your 2wd car", "internal codes or numbers (2wd)"),
        ("You cannot reach Sissu", "too certain (cannot)"),
        ("Travel is impossible; safety guaranteed", "too certain (guaranteed, impossible)"),
        ("You will not be able to cross", "too certain (will not be able)"),
    ],
)
def test_style_problems(text, expected):
    (problem,) = p.style_problems("alert_text", text)
    assert expected in problem


def test_style_violation_retries_then_falls_back(store):
    coded = GOOD_PLAN.model_copy(
        update={"alert_text": "Sun 20 Dec, ATN-SIS: closed, confidence 0.9. You cannot go."}
    )
    plan = FakePlan(coded, coded)
    report = run(store, [item(CLOSURE)], plan=plan)
    assert report.plan_source == "fallback" and len(plan.calls) == 2
    feedback = plan.calls[1][1]
    assert "internal codes or numbers (ATN-SIS, confidence)" in feedback
    assert "too certain (cannot)" in feedback
    assert p.style_problems("alert_text", report.alert_text) == []


def test_check_plan_rules():
    assert p.check_plan(GOOD_PLAN) == []
    problems = p.check_plan(p.AlertPlan(alert_text="a" * 401, plan_b="Head to Shimla via Kufri."))
    assert problems[0] == "alert_text is 401 characters; the limit is 400"
    assert "Shimla, Kufri" in problems[1]
    assert p.check_plan(p.AlertPlan(alert_text=" ", plan_b="")) == [
        "alert_text is empty",
        "plan_b is empty",
    ]


def test_places_lists():
    assert not set(ALLOWED_PLACES) & set(OFF_CORRIDOR_PLACES)
    assert off_corridor_places("Lahaul and Spiti police say stay in Manali.") == []
    assert off_corridor_places("Drive on to Spiti, then Kaza; skip Rohtang.") == [
        "Spiti",
        "Kaza",
        "Rohtang",
    ]
    assert off_corridor_places("Check billing with the hotel.") == []  # not Billing the town


def test_notifier_failure_is_recorded_and_decision_kept(store):
    report = run(store, [item(CLOSURE)], notifier=Recorder(fail=True))
    assert report.alerted is False and any("telegram down" in e for e in report.errors)
    assert store.latest_decision(TRIP_ID).alert_text == GOOD_PLAN.alert_text


# --- report ------------------------------------------------------------------------------------


def test_usage_and_cost_are_reported(store):
    report = run(store, [item(CLOSURE), item("guide")])
    by_model = {u.model_id: u for u in report.usage}
    lite, pro = by_model["us.amazon.nova-2-lite-v1:0"], by_model["us.amazon.nova-pro-v1:0"]
    assert (lite.calls, lite.input_tokens, lite.output_tokens) == (2, 2000, 200)
    assert lite.approx_cost_usd == pytest.approx((2000 * 0.33 + 200 * 2.75) / 1e6)
    assert pro.approx_cost_usd == pytest.approx((2000 * 0.80 + 200 * 3.20) / 1e6)
    assert set(report.timings_s) == {"extract", "plan", "total"}
    text = p.format_report(report)
    assert "plan: model" in text and "us.amazon.nova-pro-v1:0: 1 call(s)" in text


def test_approx_cost_unknown_model():
    assert p.approx_cost("us.anthropic.something", 10, 10) is None
    assert p.approx_cost("global.amazon.nova-2-lite-v1:0", 1_000_000, 0) == 0.33


def test_plan_context_is_plain_words_with_safe_stops(store):
    trip, days = store.get_trip(TRIP_ID), store.get_trip_days(TRIP_ID)
    decision = p.assess_trip(trip, days, [], [], NOW).model_copy(
        update={
            "bands": {**dict.fromkeys(p.SEGMENT_BY_ID, "green"), "SOL-ATS": "red"},
            "why": ["SOL-ATS: restricted_4x4 (police, 1.0h old, conf 0.7)"],
        }
    )
    on_bad = p.to_road_signals(
        item("x", minutes_ago=60),
        p.ExtractionResult(
            is_road_status_report=True, reason="r", signals=[sig(["SOL-ATS"], "restricted_4x4")]
        ),
        NOW,
    )[0]
    on_green = p.to_road_signals(item("y"), CLOSURE_RESULT, NOW)[0]  # ATN-SIS is green here
    wx = WeatherSnapshot(
        segment_id="SOL-ATS",
        fetched_at=NOW,
        snowfall_cm_next_12h=12.0,
        snowfall_cm_next_24h=20.0,
        min_temp_c_next_12h=-6.0,
    )
    ctx = p.plan_context(trip, days, decision, NOW, on_bad + on_green, [wx])
    assert ctx["trip"]["vehicle"] == "a two-wheel-drive car"
    sunday = next(d for d in ctx["remaining_days"] if d["day"] == "Sun 20 Dec")
    assert sunday["safe_stop"] == "Solang" and sunday["hotel_change_needed"] is True
    assert {"name": "Solang → Atal Tunnel (S)", "status": "avoid"} in sunday["segments"]
    others = [d for d in ctx["remaining_days"] if d is not sunday]
    assert all("safe_stop" not in d and "hotel_change_needed" not in d for d in others)
    assert ctx["reports"] == [
        "Solang → Atal Tunnel (S): open only to 4x4 vehicles. Police closed the road to Sissu. "
        "(Lahaul-Spiti Police, 1 h ago)"
    ]
    assert ctx["weather"] == [
        "Solang → Atal Tunnel (S): 12 cm of snow forecast in the next 12 h, low of -6 °C "
        "(icy roads likely) (forecast)"
    ]
    text = str(ctx)
    assert not p.BANNED_TOKENS.search(text) and "0." not in text


# --- hotel draft rule --------------------------------------------------------------------------


def test_no_draft_when_red_is_only_today(store):
    sunday = NOW + timedelta(days=1)  # Sun 20 Dec, the Sissu day, is today now
    published = sunday - timedelta(minutes=10)
    closure = FeedItem(
        item_id=feed_item_id(None, CLOSURE, published),
        feed="news",
        title=CLOSURE,
        published=published,
        summary="x",
        matched_segments=["ATN-SIS"],
    )
    report = run(store, [closure], now=sunday)
    assert report.bands["ATN-SIS"] == "red" and report.alerted
    assert report.draft_id is None  # the model offered a hotel_request; the rule says no


def test_no_draft_for_amber_future_day(store):
    one_way = p.ExtractionResult(
        is_road_status_report=True, reason="r", signals=[sig(["SOL-ATS"], "one_way")]
    )
    title = "One-way traffic beyond Solang"
    report = run(store, [item(title)], extract=FakeExtract({title: one_way}))
    assert report.bands["SOL-ATS"] == "amber" and report.alerted and report.draft_id is None


def test_draft_uses_template_when_model_gives_none_or_codes(store):
    for hotel_request in (None, "Move our SOL-ATS trip, restricted_4x4 now"):
        plan = FakePlan(GOOD_PLAN.model_copy(update={"hotel_request": hotel_request}))
        report = run(store, [item(CLOSURE)], plan=plan)
        draft = store.get_draft(TRIP_ID, report.draft_id)
        assert draft.body.startswith("Hello,")
        assert "Mon 21 Dec" not in draft.body and "Sun 20 Dec" in draft.body
        assert not p.BANNED_TOKENS.search(draft.body)
        store.state["decisions"].clear()  # next loop iteration alerts again


def test_draft_goes_to_the_trip_hotel_email(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_HOTEL_EMAIL", "env@example.org")
    store = LocalStore(tmp_path, demo_dates=True, today=date(2026, 12, 19))
    store.trips = [
        t.model_copy(update={"hotel_email": "frontdesk@hotel.example"}) for t in store.trips
    ]
    report = run(store, [item(CLOSURE)])
    assert store.get_draft(TRIP_ID, report.draft_id).to == "frontdesk@hotel.example"


def test_old_items_are_skipped_without_a_model_call(store):
    extract = FakeExtract({CLOSURE: CLOSURE_RESULT})
    old = item(CLOSURE, minutes_ago=49 * 60)
    report = run(store, [old], extract=extract)
    assert extract.calls == [] and report.items_considered == 0 and report.signals_saved == 0
    (outcome,) = report.items
    assert outcome.is_report is False and "older than 48 h" in outcome.reason
    assert not report.alerted


def test_stale_signals_are_dropped():
    result = p.ExtractionResult(
        is_road_status_report=True,
        reason="r",
        signals=[
            sig(["ATN-SIS"], reported_at="2024-01-06T11:00:00+05:30"),
            sig(["SOL-ATS"], reported_at="2026-12-19T14:30:00+05:30"),
        ],
    )
    kept, dropped = p.to_road_signals(item("x", minutes_ago=30), result, NOW)
    assert [s.segment_ids for s in kept] == [["SOL-ATS"]] and dropped == 1


# --- Plan B only names places reachable over clear road ------------------------------------------


def _amber_amber_red(store):
    """The demo case: MNL-SOL and SOL-ATS amber, ATN-SIS red (shared/fixtures/decision.json)."""
    trip, days = store.get_trip(TRIP_ID), store.get_trip_days(TRIP_ID)
    bands = {**dict.fromkeys(p.SEGMENT_BY_ID, "green")}
    bands |= {"MNL-SOL": "amber", "SOL-ATS": "amber", "ATN-SIS": "red"}
    risks = {s: {"green": 0.0, "amber": 0.4, "red": 0.8}[b] for s, b in bands.items()}
    decision = p.assess_trip(trip, days, [], [], NOW).model_copy(
        update={"bands": bands, "segment_risks": risks}
    )
    return trip, days, decision


def test_safe_stop_is_where_the_day_first_goes_wrong(store):
    _, days, decision = _amber_amber_red(store)
    assert p.safe_stops(days, decision, NOW) == ["Manali"]


def test_plan_context_lists_only_green_reachable_places(store):
    trip, days, decision = _amber_amber_red(store)
    places = p.plan_context(trip, days, decision, NOW)["places_you_may_name"]
    assert {"Manali", "Kullu", "Delhi"} <= set(places)
    for gone in ("Solang", "Solang Nala", "Atal Tunnel", "Dhundhi", "Marhi", "Sissu", "Keylong"):
        assert gone not in places


def test_check_plan_rejects_a_place_behind_an_amber_segment(store):
    _, days, decision = _amber_amber_red(store)
    stops = p.safe_stops(days, decision, NOW)
    solang = p.AlertPlan(
        alert_text="Sun 20 Dec, Manali → Solang Nala: reports of trouble.",  # alert may name it
        plan_b="Stay in Manali and spend Sunday at Solang Nala instead. Follow police advice.",
    )
    (problem,) = p.check_plan(solang, decision.bands, stops)
    assert "Solang Nala" in problem and "places_you_may_name" in problem
    ok = solang.model_copy(
        update={"plan_b": "Stay in Manali on Sunday and check for updates. Follow police."}
    )
    assert p.check_plan(ok, decision.bands, stops) == []
    assert p.check_plan(solang) == []  # no bands, no reachability check


def test_planner_that_keeps_suggesting_solang_ends_in_the_template(store):
    solang = GOOD_PLAN.model_copy(
        update={"plan_b": "Stay in Manali and visit Solang Nala instead. Follow police."}
    )
    closure_amber = p.ExtractionResult(
        is_road_status_report=True,
        reason="r",
        signals=[sig(["MNL-SOL"], "closed", source_type="police", confidence=0.5)],
    )
    plan = FakePlan(solang, solang)
    report = run(
        store,
        [item(CLOSURE), item("Solang road one-way")],
        extract=FakeExtract({CLOSURE: CLOSURE_RESULT, "Solang road one-way": closure_amber}),
        plan=plan,
    )
    assert report.bands["MNL-SOL"] != "green"
    assert report.plan_source == "fallback" and len(plan.calls) == 2
    assert "Solang Nala" in plan.calls[1][1]  # retry feedback names the offending place
    assert "Solang" not in report.plan_b and "Wait in Manali" in report.plan_b


def test_template_never_names_a_blocked_place(store):
    trip, days, decision = _amber_amber_red(store)
    plan = p.fallback_plan(trip, days, decision, NOW)
    assert p.check_plan(plan, decision.bands, p.safe_stops(days, decision, NOW)) == []
    assert "Wait in Manali" in plan.plan_b and "Solang" not in plan.plan_b


# --- run records (what the dashboard timeline shows) ---------------------------------------------


def test_a_run_stores_a_compact_record(store):
    report = run(store, [item(CLOSURE), item("Best time to visit Manali")])
    (rec,) = store.list_runs(TRIP_ID)
    assert rec.at == report.decision_at == store.latest_decision(TRIP_ID).at
    assert (rec.trigger, rec.items_in, rec.items_kept) == ("news", 2, 1)
    assert [r.title for r in rec.items_rejected] == ["Best time to visit Manali"]
    assert rec.items_rejected[0].reason == "travel guide"
    assert rec.signals_saved == 1 and rec.alerted and rec.changed and rec.draft_id
    assert rec.bands["ATN-SIS"] == "red" and rec.plan_source == "model"
    assert rec.models == ["us.amazon.nova-2-lite-v1:0", "us.amazon.nova-pro-v1:0"]
    assert rec.tokens.input == 4000 and rec.tokens.output == 400  # 2 extract calls + 1 plan
    assert rec.duration_ms >= 0


def test_record_cuts_titles_and_reasons_to_80_characters(store):
    long_title = "A very long headline about the Manali travel season " * 4
    results = {
        long_title.strip()[:100]: p.ExtractionResult(
            is_road_status_report=False, reason="not about the road right now " * 6
        )
    }
    run(store, [item(long_title.strip()[:100])], extract=FakeExtract(results))
    (rejected,) = store.list_runs(TRIP_ID)[0].items_rejected
    assert len(rejected.title) <= 80 and len(rejected.reason) <= 80


def test_second_run_adds_a_second_record_newest_first(store):
    run(store, [item(CLOSURE)])
    run(store, [item(CLOSURE)], now=NOW + timedelta(minutes=30))
    runs = store.list_runs(TRIP_ID)
    assert [r.alerted for r in runs] == [False, True] and runs[0].at > runs[1].at


def test_unknown_trip_stores_no_record(store):
    payload = AgentPayload(trip_id="nope", new_items=[])
    p.run(payload, store, Recorder(), NOW, extract=FakeExtract(), plan=FakePlan())
    assert store.list_runs("nope") == []


def test_a_failing_record_store_never_fails_the_run(store, monkeypatch):
    def boom(_):
        raise RuntimeError("table throttled")

    monkeypatch.setattr(store, "put_run", boom)
    report = run(store, [item(CLOSURE)])
    assert report.alerted and any("run record" in e for e in report.errors)


def test_articles_opened_is_counted_from_tool_metrics():
    class Tool:
        call_count = 2

    class Metrics:
        tool_metrics = {"read_article": Tool()}

    assert p._tool_calls(Metrics(), "read_article") == 2
    assert p._tool_calls(object(), "read_article") == 0
    report = p.RunReport(trip_id="t", trigger="news")
    p._add_usage(report, p.Usage("m", 1, 1, 1, 0.1, articles_opened=2))
    assert report.articles_opened == 2


# --- a plan that is useful: context, examples, template, notes ---------------------------------


def test_plan_context_masks_blocked_places_and_names_affected_plans(store):
    trip, days, decision = _amber_amber_red(store)
    ctx = p.plan_context(trip, days, decision, NOW, trigger="news")
    sunday, monday = ctx["affected_plans"]
    assert sunday["refer_to_it_as"] == "Sunday's plan" and sunday["wait_in"] == "Manali"
    # the activity text is shown without the places the plan may not name
    assert sunday["planned"] == (
        "Snow day at [affected place] via the [affected place], back to Manali by evening"
    )
    assert "Solang" not in monday["planned"] and "[affected place]" in monday["planned"]
    assert sunday["swap_with"] == "Tuesday's plan (clear road)"  # the first all-clear later day
    assert ctx["next_check"] == "at 16:00 IST"  # NOW is 15:30 IST; a tick is 30 min away


def test_next_check_is_an_upper_bound_after_a_replay():
    assert p.next_check("replay", NOW) == "by 16:00 IST"
    assert p.next_check("news", NOW) == "at 16:00 IST"


def test_the_prompt_examples_pass_the_guard():
    """The two few-shot plans in PLAN_SYSTEM must obey the rules they teach."""
    from agent.prompts import (
        EXAMPLE_A_ALERT,
        EXAMPLE_A_PLAN_B,
        EXAMPLE_B_ALERT,
        EXAMPLE_B_PLAN_B,
        PLAN_SYSTEM,
    )

    green = dict.fromkeys(p.SEGMENT_BY_ID, "green")
    a_bands = green | {"MANDI-KUL": "red"}  # Mandi is the stop
    b_bands = green | {"SOL-ATS": "amber"}  # Solang is the stop
    for alert, text, bands, stops in (
        (EXAMPLE_A_ALERT, EXAMPLE_A_PLAN_B, a_bands, ["Mandi"]),
        (EXAMPLE_B_ALERT, EXAMPLE_B_PLAN_B, b_bands, ["Solang"]),
    ):
        plan = p.AlertPlan(alert_text=alert, plan_b=text)
        assert p.check_plan(plan, bands, stops) == []  # incl. the 400-character alert limit
        assert text in PLAN_SYSTEM and alert in PLAN_SYSTEM


def test_template_is_specific_and_conditional(store):
    trip, days, decision = _amber_amber_red(store)
    plan = p.fallback_plan(trip, days, decision, NOW, trigger="replay")
    assert plan.plan_b == (
        "Wait in Manali for now and keep Sunday's plan on hold. The agent checks again by 16:00 "
        "IST: if the police or district administration report the road beyond Manali open by "
        "then, you can still go ahead with Sunday's plan; otherwise swap it with Tuesday's plan, "
        "which uses only clear road. Follow all police instructions."
    )
    # the alert names the activity and the other stretches to take care on; plan_b names only Manali
    assert "Snow day at Sissu" in plan.alert_text
    assert "Take care on: Manali → Solang Nala, Solang → Atal Tunnel (S)." in plan.alert_text
    assert len(plan.alert_text) <= 400


def test_template_without_a_clear_day_to_swap_stays_put(store):
    trip, days, decision = _amber_amber_red(store)
    days = [d for d in days if d.date != date(2026, 12, 22)]  # drop the only all-clear day
    plan = p.fallback_plan(trip, days, decision, NOW)
    assert "otherwise stay in Manali and move it to another day." in plan.plan_b


def test_rejection_reasons_are_plain_and_land_in_the_run_record(store):
    solang = GOOD_PLAN.model_copy(
        update={"plan_b": "Stay in Manali and visit Solang Nala and Sissu instead."}
    )
    closure_red = p.ExtractionResult(
        is_road_status_report=True, reason="r", signals=[sig(["MNL-SOL"], "closed")]
    )
    plan = FakePlan(solang, solang)
    report = run(
        store,
        [item("Solang road closed")],
        extract=FakeExtract({"Solang road closed": closure_red}),
        plan=plan,
    )
    assert report.plan_source == "fallback"
    assert report.plan_notes == [
        "Model plan rejected: named Solang Nala and Sissu, which are blocked.",
        "Retry rejected: named Solang Nala and Sissu, which are blocked.",
        "Used the safe template instead.",
    ]
    (rec,) = store.list_runs(TRIP_ID)
    assert rec.plan_notes == report.plan_notes


def test_a_clean_model_plan_leaves_no_notes(store):
    report = run(store, [item(CLOSURE)], extract=FakeExtract({CLOSURE: CLOSURE_RESULT}))
    assert report.plan_source == "model" and report.plan_notes == []
