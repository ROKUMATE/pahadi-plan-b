"""Itinerary parser with a fake Bedrock client (no network)."""

import json
from datetime import date, datetime, timedelta

import pytest

from api import handler as h
from api.parse import ParseError, ParseUnavailable, parse_itinerary
from api.tests.test_handler import call, svc  # noqa: F401  (fixture)
from shared.corridor import IST

TODAY = date(2026, 12, 19)
GOOD = {
    "label": "Delhi to Manali, 26-29 Dec",
    "vehicle": "4x4",
    "days": [
        {
            "date": "2026-12-26",
            "segment_ids": ["DEL-CHD", "CHD-MANDI", "MANDI-KUL", "KUL-MNL"],
            "activity": "Drive Delhi to Manali",
        },
        {
            "date": "2026-12-27",
            "segment_ids": ["MNL-SOL", "SOL-ATS", "ATN-SIS"],
            "activity": "Sissu snow day",
        },
        {"date": "2026-12-28", "segment_ids": ["MNL-SOL"], "activity": "Solang"},
        {
            "date": "2026-12-29",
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
    assert call(svc, "POST /trips/parse", {})[0] == 400
    assert call(svc, "POST /trips/parse", {"text": "   "})[0] == 400
    assert call(svc, "POST /trips/parse", {"text": "x" * 4001})[0] == 400
    assert svc.bedrock is None  # rejected before any model call

    svc.bedrock = FakeBedrock("not json", "still not json")
    status, body = call(svc, "POST /trips/parse", {"text": SAMPLE})
    assert status == 422 and "could not read that itinerary" in body["error"]

    svc.bedrock = FakeBedrock(RuntimeError("AccessDenied"))
    assert call(svc, "POST /trips/parse", {"text": SAMPLE})[0] == 502
    assert h.ROUTES["POST /trips/parse"] is h.parse_trip
