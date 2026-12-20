"""Offline checks for the deploy scripts' pure parts."""

from datetime import date

import seed_demo_trip
import set_webhook


def test_demo_trip_starts_today_with_chat_and_hotel():
    trip, days = seed_demo_trip.demo_trip(date(2026, 12, 19), "4242", "frontdesk@hotel.example")
    assert trip.start_date == date(2026, 12, 19) and trip.end_date == date(2026, 12, 22)
    assert trip.chat_id == "4242" and trip.hotel_email == "frontdesk@hotel.example"
    assert [d.date.day for d in days] == [19, 20, 21, 22]
    assert days[1].segment_ids == ["MNL-SOL", "SOL-ATS", "ATN-SIS"]


def test_demo_trip_without_hotel():
    trip, _ = seed_demo_trip.demo_trip(date(2026, 12, 19), "4242", "")
    assert trip.hotel_email is None


def test_webhook_params():
    params = set_webhook.webhook_params("https://x.example/telegram/webhook", "abc")
    assert params["allowed_updates"] == ["callback_query", "message"]
    assert params["secret_token"] == "abc" and params["drop_pending_updates"] is True


def test_web_data_files_are_in_sync_and_valid():
    import export_web_data as ex

    assert ex.main(["--check"]) == 0, "run: python scripts/export_web_data.py"
    data = ex.build()
    timeline = data[ex.Path("public/mock/timeline.json")]
    kinds = [e["kind"] for e in timeline["entries"]]
    assert kinds.count("run") == 2 and "draft" in kinds and "decision" in kinds


def test_demo_reset_signal_window_is_the_last_24_hours():
    from datetime import UTC, datetime

    import demo_reset

    lo, hi = demo_reset.signal_range(datetime(2026, 12, 20, 9, 30, tzinfo=UTC))
    assert lo == "SIG#2026-12-19T09:30:00Z#" and hi == "SIG#9"
    assert lo < "SIG#2026-12-20T00:00:00Z#abc" < hi


def test_coverage_data_groups_recognised_places_by_stretch():
    import export_web_data as ex

    from shared.corridor import SEGMENTS

    (corridor,) = ex.coverage_data()
    assert [s["id"] for s in corridor["stretches"]] == [s["id"] for s in SEGMENTS]
    places = corridor["places"]
    assert places[0] == "Delhi" and places[-1] == "Keylong"
    assert len(places) == len({p.casefold() for p in places})  # each place once
    for wanted in (
        "Ambala",
        "Chandigarh",
        "Bilaspur",
        "Bhuntar",
        "Naggar",
        "Solang",
        "Atal Tunnel",
    ):
        assert wanted in places
    assert "NH44" not in places and "Solang Nala" not in places  # not places / duplicates
    # every alias in the corridor is recognised (or is a road number or a longer form)
    flat = {p.casefold() for p in places}
    for seg in SEGMENTS:
        for alias in seg["aliases"]:
            assert (
                alias.casefold() in flat
                or alias.startswith(("NH",))
                or any(alias.casefold().startswith(p + " ") for p in flat)
            )
