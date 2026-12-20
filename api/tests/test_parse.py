"""Itinerary parser with a fake Bedrock client (no network)."""

import json
import os
from datetime import date, datetime, timedelta

import pytest

from api import handler as h
from api.parse import NotCovered, ParseError, ParseUnavailable, parse_itinerary
from api.tests.test_handler import call, svc  # noqa: F401  (fixture)
from shared.corridor import IST

TODAY = date(2026, 12, 19)
GOOD = {
    "label": "Delhi to Manali, 26-29 Dec",
    "vehicle": "4x4",
    "days": [
        {
            "date": "2026-12-26",
            "places": ["Delhi", "Manali"],
            "segment_ids": ["DEL-CHD", "CHD-MANDI", "MANDI-KUL", "KUL-MNL"],
            "activity": "Drive Delhi to Manali",
        },
        {
            "date": "2026-12-27",
            "places": ["Sissu"],
            "segment_ids": ["MNL-SOL", "SOL-ATS", "ATN-SIS"],
            "activity": "Sissu snow day",
        },
        {
            "date": "2026-12-28",
            "places": ["Solang"],
            "segment_ids": ["MNL-SOL"],
            "activity": "Solang",
        },
        {
            "date": "2026-12-29",
            "places": ["Manali", "Delhi"],
            "segment_ids": ["KUL-MNL", "MANDI-KUL", "CHD-MANDI", "DEL-CHD"],
            "activity": "Back to Delhi",
        },
    ],
}
SAMPLE = "Dec 26 drive Delhi to Manali, 27 Sissu snow day, 28 Solang, 29 back"


class FakeBedrock:
    def __init__(self, *replies: str | Exception) -> None:
        self.replies, self.calls = list(replies), []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies[min(len(self.calls), len(self.replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return {"output": {"message": {"role": "assistant", "content": [{"text": reply}]}}}


def test_valid_answer_is_parsed_and_sorted():
    shuffled = {**GOOD, "days": GOOD["days"][::-1]}
    client = FakeBedrock("```json\n" + json.dumps(shuffled) + "\n```")
    parsed = parse_itinerary(client, SAMPLE, TODAY)
    assert parsed.vehicle == "4x4" and len(parsed.days) == 4
    assert [d.date.day for d in parsed.days] == [26, 27, 28, 29]
    (call_,) = client.calls
    assert call_["inferenceConfig"]["temperature"] == 0.0
    assert "<itinerary>" in call_["messages"][0]["content"][0]["text"]
    assert "TODAY: 2026-12-19" in call_["messages"][0]["content"][0]["text"]
    assert "SOL-ATS" in call_["system"][0]["text"]  # corridor ids and aliases are given


def test_vehicle_may_be_unknown():
    reply = json.dumps({**GOOD, "vehicle": None})
    assert parse_itinerary(FakeBedrock(reply), SAMPLE, TODAY).vehicle is None


def test_unknown_segment_id_retries_once_with_the_errors():
    bad = json.loads(json.dumps(GOOD))
    bad["days"][1]["segment_ids"] = ["MNL-SOL", "ROHTANG"]
    client = FakeBedrock(json.dumps(bad), json.dumps(GOOD))
    parsed = parse_itinerary(client, SAMPLE, TODAY)
    assert len(client.calls) == 2 and len(parsed.days) == 4
    retry = client.calls[1]["messages"]
    assert retry[1]["role"] == "assistant" and retry[2]["role"] == "user"
    assert "unknown segment id 'ROHTANG'" in retry[2]["content"][0]["text"]


@pytest.mark.parametrize(
    "reply",
    [
        "I could not find a trip in that text.",
        json.dumps({**GOOD, "days": []}),
        json.dumps({**GOOD, "days": [GOOD["days"][0], GOOD["days"][0]]}),  # same date twice
        json.dumps({**GOOD, "extra": 1}),
    ],
)
def test_two_bad_answers_raise_parse_error(reply):
    client = FakeBedrock(reply, reply)
    with pytest.raises(ParseError, match="could not read that itinerary"):
        parse_itinerary(client, SAMPLE, TODAY)
    assert len(client.calls) == 2


def test_no_itinerary_answer_is_422_without_a_retry():
    client = FakeBedrock('{"error": "no itinerary found"}')
    with pytest.raises(ParseError, match="no itinerary found in that text"):
        parse_itinerary(client, "hello there", TODAY)
    assert len(client.calls) == 1


def test_dates_far_from_today_are_rejected():
    old = {**GOOD, "days": [{**GOOD["days"][0], "date": "2024-12-26"}]}
    client = FakeBedrock(json.dumps(old), json.dumps(GOOD))
    assert len(parse_itinerary(client, SAMPLE, TODAY).days) == 4
    assert "not a sensible trip date" in client.calls[1]["messages"][2]["content"][0]["text"]


def test_bedrock_failure_is_unavailable_not_retried():
    client = FakeBedrock(RuntimeError("throttled"))
    with pytest.raises(ParseUnavailable):
        parse_itinerary(client, SAMPLE, TODAY)
    assert len(client.calls) == 1


# --- the route -------------------------------------------------------------------------------


def _today_ist() -> date:
    return datetime.now(IST).date()


def _reply_for_today() -> str:
    start = _today_ist() + timedelta(days=7)
    days = [
        {**d, "date": (start + timedelta(days=i)).isoformat()} for i, d in enumerate(GOOD["days"])
    ]
    return json.dumps({**GOOD, "days": days})


def test_route_returns_the_proposal_and_stores_nothing(svc):  # noqa: F811
    svc.bedrock = FakeBedrock(_reply_for_today())
    status, body = call(svc, "POST /trips/parse", {"text": SAMPLE})
    assert status == 200 and len(body["days"]) == 4 and body["label"].startswith("Delhi")
    assert [t.trip_id for t in svc.store.list_active_trips(datetime.now(IST))] == ["fam-1"]


def test_route_errors(svc):  # noqa: F811
    assert call(svc, "POST /trips/parse", {})[0] == 422
    assert call(svc, "POST /trips/parse", {"text": "   "})[0] == 400
    assert call(svc, "POST /trips/parse", {"text": "x" * 4001})[0] == 422
    assert svc.bedrock is None  # rejected before any model call

    svc.bedrock = FakeBedrock("not json", "still not json")
    status, body = call(svc, "POST /trips/parse", {"text": SAMPLE})
    assert status == 422 and "could not read that itinerary" in body["error"]

    svc.bedrock = FakeBedrock(RuntimeError("AccessDenied"))
    assert call(svc, "POST /trips/parse", {"text": SAMPLE})[0] == 502
    assert h.ROUTES["POST /trips/parse"] is h.parse_trip


# --- what the itinerary really covers ---------------------------------------------------------

GWALIOR = (
    "20 Dec Gwalior to Dehradun, 21 Dec Dehradun to Mussoorie by cab, 21-22 Dec Mussoorie stay "
    "and roam, 23 Dec Mussoorie to Dehradun, 23 Dec Dehradun to Gwalior"
)


def _answer(days: list[dict], **extra) -> str:
    base = {"label": "Trip", "vehicle": None, **extra}
    return json.dumps({**base, "days": days})


def _day(day: int, places: list[str], segments: list[str], activity: str = "Drive") -> dict:
    return {
        "date": f"2026-12-{day:02d}",
        "places": places,
        "segment_ids": segments,
        "activity": activity,
    }


def test_gwalior_mussoorie_is_not_covered_even_if_the_model_forces_the_corridor():
    # the failure we saw: the model maps every day onto the Manali road
    forced = _answer(
        [
            _day(20, ["Gwalior", "Dehradun"], ["DEL-CHD", "CHD-MANDI"]),
            _day(21, ["Dehradun", "Mussoorie", "Manali"], ["MANDI-KUL", "KUL-MNL"]),
            _day(23, ["Mussoorie", "Dehradun", "Gwalior"], ["KUL-MNL", "DEL-CHD"]),
        ]
    )
    with pytest.raises(NotCovered) as raised:
        parse_itinerary(FakeBedrock(forced), GWALIOR, TODAY)
    assert raised.value.places == [
        "Gwalior",
        "Dehradun",
        "Mussoorie",
    ]  # "Manali" is not in the text
    assert str(raised.value) == (
        "Pahadi Plan B currently watches the Delhi–Manali–Atal Tunnel–Lahaul corridor. "
        "Your route (Gwalior, Dehradun, Mussoorie) isn't covered yet."
    )


def test_delhi_to_manali_is_fully_covered():
    parsed = parse_itinerary(FakeBedrock(json.dumps(GOOD)), SAMPLE, TODAY)
    assert parsed.coverage == "full" and all(d.segment_ids and not d.note for d in parsed.days)
    assert parsed.days[1].segment_ids == ["MNL-SOL", "SOL-ATS", "ATN-SIS"]  # Sissu, from Manali


def test_chandigarh_to_manali_plus_a_shimla_day_is_partial():
    text = "Dec 26 Chandigarh to Manali, Dec 27 Manali to Shimla, Dec 28 Shimla local sightseeing"
    reply = _answer(
        [
            _day(26, ["Chandigarh", "Manali"], ["CHD-MANDI", "MANDI-KUL", "KUL-MNL"]),
            _day(27, ["Manali", "Shimla"], ["KUL-MNL", "MANDI-KUL"]),
            _day(28, ["Shimla"], ["CHD-MANDI"]),
        ]
    )
    parsed = parse_itinerary(FakeBedrock(reply), text, TODAY)
    first, second, third = parsed.days
    assert parsed.coverage == "partial"
    assert first.segment_ids == ["CHD-MANDI", "MANDI-KUL", "KUL-MNL"] and first.note is None
    assert second.segment_ids == ["KUL-MNL"]  # only Manali is on the corridor: arrival segment
    assert third.segment_ids == [] and third.note == "Not on a monitored route"
    assert "Shimla" in parsed.places


def test_segments_the_day_does_not_name_are_dropped_unless_it_passes_through():
    text = "Dec 26 drive Delhi to Kullu, Dec 27 Kullu local, Dec 28 Solang"
    reply = _answer(
        [
            # Delhi → Kullu passes through Chandigarh and Mandi without naming them
            _day(26, ["Delhi", "Kullu"], ["DEL-CHD", "CHD-MANDI", "MANDI-KUL", "KUL-MNL"]),
            _day(27, ["Kullu"], ["MNL-SOL", "SOL-ATS"]),  # the model wanders off: dropped
            _day(28, ["Solang"], ["MNL-SOL"]),
        ]
    )
    first, second, third = parse_itinerary(FakeBedrock(reply), text, TODAY).days
    assert first.segment_ids == ["DEL-CHD", "CHD-MANDI", "MANDI-KUL"]  # KUL-MNL is past Kullu
    assert second.segment_ids == ["MANDI-KUL"]
    assert third.segment_ids == ["MNL-SOL"]


def test_a_day_without_places_is_unmonitored_and_places_missing_from_the_answer_retry():
    reply = _answer([{"date": "2026-12-26", "segment_ids": [], "activity": "x"}])  # no "places"
    client = FakeBedrock(reply, GWALIOR_REPLY)
    with pytest.raises(NotCovered):
        parse_itinerary(client, GWALIOR, TODAY)
    assert (
        len(client.calls) == 2 and "places" in client.calls[1]["messages"][2]["content"][0]["text"]
    )


GWALIOR_REPLY = _answer([_day(20, ["Gwalior", "Dehradun"], [])])


def test_route_not_covered_is_422_with_the_places(svc):  # noqa: F811
    svc.bedrock = FakeBedrock(GWALIOR_REPLY)
    status, body = call(svc, "POST /trips/parse", {"text": GWALIOR})
    assert status == 422 and "isn't covered yet" in body["error"]
    assert body["details"] == {"coverage": "none", "places": ["Gwalior", "Dehradun"]}


def test_route_partial_is_ok_and_carries_coverage(svc):  # noqa: F811
    text = "Dec 26 Chandigarh to Manali, Dec 28 Shimla"
    reply = _answer(
        [
            _day(26, ["Chandigarh", "Manali"], ["CHD-MANDI", "MANDI-KUL", "KUL-MNL"]),
            _day(28, ["Shimla"], []),
        ]
    )
    svc.bedrock = FakeBedrock(reply)
    status, body = call(svc, "POST /trips/parse", {"text": text})
    assert status == 200 and body["coverage"] == "partial"
    assert body["days"][1]["note"] == "Not on a monitored route"


@pytest.mark.skipif(not os.environ.get("RUN_LIVE"), reason="set RUN_LIVE=1 to call Bedrock")
def test_live_nova_2_lite_respects_the_corridor():
    import boto3

    from shared import config

    client = boto3.client("bedrock-runtime", region_name=config.REGION)
    today = date(2026, 12, 19)
    with pytest.raises(NotCovered):
        parse_itinerary(client, GWALIOR, today)
    delhi = "Dec 26 drive Delhi to Manali, 27 Sissu snow day, 28 Solang, 29 back to Delhi"
    assert parse_itinerary(client, delhi, today).coverage == "full"
    mixed = "Dec 26 Chandigarh to Manali, Dec 27 Manali to Shimla, Dec 28 Shimla local sightseeing"
    parsed = parse_itinerary(client, mixed, today)
    assert parsed.coverage == "partial" and parsed.days[-1].segment_ids == []


def test_single_place_return_day_keeps_the_road_home():
    text = "Dec 26 Delhi to Manali, Dec 29 back to Delhi"
    reply = _answer(
        [
            _day(26, ["Delhi", "Manali"], ["DEL-CHD", "CHD-MANDI", "MANDI-KUL", "KUL-MNL"]),
            _day(29, ["Delhi"], ["KUL-MNL", "MANDI-KUL", "CHD-MANDI", "DEL-CHD"]),
        ]
    )
    parsed = parse_itinerary(FakeBedrock(reply), text, TODAY)
    assert parsed.coverage == "full"
    assert parsed.days[1].segment_ids == ["KUL-MNL", "MANDI-KUL", "CHD-MANDI", "DEL-CHD"]


def test_single_place_does_not_invent_a_drive_from_nowhere():
    text = "Dec 26 Delhi to Kullu, Dec 27 Delhi sightseeing"
    reply = _answer(
        [_day(26, ["Delhi", "Kullu"], ["DEL-CHD"]), _day(27, ["Delhi"], ["DEL-CHD", "CHD-MANDI"])]
    )
    parsed = parse_itinerary(FakeBedrock(reply), text, TODAY)
    # Delhi alone has no road into it, and Mandi (the far end) is never named: nothing monitored
    assert parsed.days[1].segment_ids == [] and parsed.coverage == "partial"


def test_prompt_asks_for_every_day_and_dateless_labels():
    from api.parse import SYSTEM

    assert "Output EVERY day" in SYSTEM and "one entry per date" in SYSTEM
    assert "26-29 Dec" not in SYSTEM  # a dated example leaked into labels of other trips
