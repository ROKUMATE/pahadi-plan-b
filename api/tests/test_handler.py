"""API Lambda tests with fakes: LocalStore in tmp_path, recorded Telegram/SES/Lambda calls."""

import json
from datetime import UTC, date, datetime

import httpx
import pytest

from api import handler as h
from api import ses
from api.telegram import TelegramApi, TelegramError, updated_message, verify_webhook
from shared.schemas import Decision, Draft, RunRecord, Trip, TripDay
from shared.store import LocalStore

SECRET = "s3cret-Token_value"
CHAT = "4242"
NOW = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)
TRIP = Trip(
    trip_id="fam-1",
    chat_id=CHAT,
    vehicle="2wd",
    start_date=date(2026, 12, 19),
    end_date=date(2026, 12, 20),
    label="Family trip",
)
DAYS = [
    TripDay(trip_id="fam-1", date=date(2026, 12, 19), segment_ids=["KUL-MNL"], activity="drive"),
    TripDay(trip_id="fam-1", date=date(2026, 12, 20), segment_ids=["ATN-SIS"], activity="Sissu"),
]
DRAFT = Draft(
    draft_id="a1b2c3d4e5f6",
    trip_id="fam-1",
    to="frontdesk@hotel.example",
    subject="Change request",
    body="Please move our Sissu day.",
    status="PENDING",
    created_at=NOW,
)


class FakeTelegram:
    def __init__(self, fail: bool = False) -> None:
        self.answers: list[tuple[str, str]] = []
        self.edits: list[tuple[dict, str, list]] = []
        self.fail = fail

    def answer(self, callback_id: str, text: str) -> None:
        if self.fail:
            raise TelegramError("answerCallbackQuery failed: HTTP 400: query is too old")
        self.answers.append((callback_id, text))

    def edit(self, message: dict, text: str, keyboard: list) -> None:
        self.edits.append((message, text, keyboard))


class FakeLambda:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def invoke(self, **kwargs) -> dict:
        self.calls.append(kwargs)
        return {"StatusCode": 202}


@pytest.fixture
def svc(tmp_path):
    store = LocalStore(tmp_path, trips=[TRIP], days=DAYS)
    store.put_draft(DRAFT)
    sent: list[Draft] = []

    def send_draft(draft: Draft) -> str:
        sent.append(draft)
        return f"ses-{len(sent)}"

    services = h.Services(
        store=store,
        telegram=FakeTelegram(),
        send_draft=send_draft,
        lambda_client=FakeLambda(),
        webhook_secret=lambda: SECRET,
        collector_function="ppb-collector",
    )
    services.sent = sent  # type: ignore[attr-defined]
    return services


def call(svc, route: str, body=None, path=None, headers=None) -> tuple[int, dict]:
    event = {
        "routeKey": route,
        "pathParameters": path or {},
        "headers": headers or {},
        "body": None if body is None else json.dumps(body),
        "isBase64Encoded": False,
    }
    response = h.handler(event, None, svc)
    return response["statusCode"], json.loads(response["body"])


# --- trips ----------------------------------------------------------------------------------------


NEW_TRIP = {
    "label": "Winter trip: Manali & Sissu",
    "vehicle": "4x4",
    "start_date": "2026-12-26",
    "days": [
        {
            "date": "2026-12-27",
            "segment_ids": ["MNL-SOL", "SOL-ATS", "ATN-SIS"],
            "activity": "Sissu",
        },
        {"date": "2026-12-26", "segment_ids": ["DEL-CHD"], "activity": "Drive"},
    ],
}


def test_create_trip(svc):
    status, body = call(svc, "POST /trips", NEW_TRIP)
    assert status == 201
    trip_id = body["trip"]["trip_id"]
    assert trip_id.startswith("winter-trip-manali-sissu-") and len(trip_id) <= 31
    assert body["trip"]["end_date"] == "2026-12-27" and body["trip"]["chat_id"] is None
    assert [d["date"] for d in body["days"]] == ["2026-12-26", "2026-12-27"]
    assert svc.store.get_trip(trip_id).vehicle == "4x4"
    assert len(svc.store.get_trip_days(trip_id)) == 2


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"days": [{"date": "2026-12-26", "segment_ids": ["ROHTANG"], "activity": "x"}]}, "days"),
        ({"vehicle": "bike"}, "vehicle"),
        ({"surprise": 1}, "surprise"),
        ({"hotel_email": "not-an-email"}, "hotel_email"),
    ],
)
def test_create_trip_validation(svc, change, error):
    status, body = call(svc, "POST /trips", {**NEW_TRIP, **change})
    assert status == 422 and body["error"].startswith(f"invalid request body: {error}")
    assert any(d["loc"].startswith(error) for d in body["details"])


def test_create_trip_date_rules(svc):
    twice = {**NEW_TRIP, "days": [NEW_TRIP["days"][1], NEW_TRIP["days"][1]]}
    assert call(svc, "POST /trips", twice) == (400, {"error": "days must have distinct dates"})
    early = {**NEW_TRIP, "start_date": "2026-12-27"}
    assert call(svc, "POST /trips", early) == (400, {"error": "a day is before start_date"})


def test_get_trip(svc):
    status, body = call(svc, "GET /trips/{trip_id}", path={"trip_id": "fam-1"})
    assert status == 200 and body["trip"]["label"] == "Family trip"
    assert len(body["days"]) == 2 and body["latest_decision"] is None
    svc.store.put_decision(
        Decision(trip_id="fam-1", at=NOW, segment_risks={}, bands={}, changed=False, why=[])
    )
    _, body = call(svc, "GET /trips/{trip_id}", path={"trip_id": "fam-1"})
    assert body["latest_decision"]["at"] == "2026-12-19T10:00:00Z"
    assert call(svc, "GET /trips/{trip_id}", path={"trip_id": "nope"})[0] == 404


def test_timeline_newest_first_with_drafts(svc):
    for minute in (0, 30, 15):
        svc.store.put_decision(
            Decision(
                trip_id="fam-1",
                at=NOW.replace(minute=minute),
                segment_risks={"ATN-SIS": 0.8},
                bands={"ATN-SIS": "red"},
                changed=minute == 0,
                alert_text="Sun: closed",
                plan_b="Stay in Manali",
                why=["ATN-SIS: closed"],
            )
        )
    status, body = call(svc, "GET /trips/{trip_id}/timeline", path={"trip_id": "fam-1"})
    assert status == 200
    assert [d["at"][14:16] for d in body["decisions"]] == ["30", "15", "00"]
    first = body["decisions"][0]
    assert {"bands", "why", "alert_text", "plan_b"} <= set(first)
    assert body["drafts"] == [json.loads(DRAFT.model_dump_json())]
    assert call(svc, "GET /trips/{trip_id}/timeline", path={"trip_id": "x"})[0] == 404


def test_timeline_merges_runs_decisions_and_drafts_newest_first(svc):
    for minute in (10, 40):
        at = NOW.replace(minute=minute)
        svc.store.put_decision(
            Decision(
                trip_id="fam-1",
                at=at,
                segment_risks={"ATN-SIS": 0.8},
                bands={"ATN-SIS": "red"},
                changed=True,
                why=["ATN-SIS: closed"],
            )
        )
        svc.store.put_run(
            RunRecord(trip_id="fam-1", at=at, trigger="replay", items_in=4, items_kept=3)
        )
    status, body = call(svc, "GET /trips/{trip_id}/timeline", path={"trip_id": "fam-1"})
    assert status == 200
    # DRAFT was created at NOW (minute 0): older than both runs
    assert [(e["kind"], e["at"][14:16]) for e in body["entries"]] == [
        ("decision", "40"),
        ("run", "40"),
        ("decision", "10"),
        ("run", "10"),
        ("draft", "00"),
    ]
    run_entry = body["entries"][1]
    assert run_entry["trigger"] == "replay" and run_entry["items_kept"] == 3
    draft_entry = body["entries"][-1]
    assert draft_entry["draft_id"] == DRAFT.draft_id and draft_entry["status"] == "PENDING"
    assert len(body["decisions"]) == 2 and len(body["drafts"]) == 1  # legacy keys stay


# --- replay ---------------------------------------------------------------------------------------


def test_replay_is_async(svc):
    status, body = call(svc, "POST /replay", {"trip_id": "fam-1"})
    assert status == 202 and body == {"status": "accepted", "trip_id": "fam-1"}
    (invoke,) = svc.lambda_client.calls
    assert invoke["FunctionName"] == "ppb-collector" and invoke["InvocationType"] == "Event"
    assert json.loads(invoke["Payload"]) == {"mode": "replay", "trip_id": "fam-1"}


def test_replay_errors(svc):
    assert call(svc, "POST /replay", {"trip_id": "nope"})[0] == 404
    assert call(svc, "POST /replay", {})[0] == 422
    svc.collector_function = ""
    assert call(svc, "POST /replay", {"trip_id": "fam-1"})[0] == 503
    assert svc.lambda_client.calls == []


def test_unknown_route_and_crash(svc):
    assert call(svc, "DELETE /trips")[0] == 404
    svc.store = None  # every route that touches the store now crashes
    assert call(svc, "GET /trips/{trip_id}", path={"trip_id": "fam-1"}) == (
        500,
        {"error": "internal error"},
    )


# --- Telegram webhook -----------------------------------------------------------------------------


def keyboard(draft_id: str | None = "a1b2c3d4e5f6") -> list[list[dict]]:
    rows = [[{"text": "✅ Got it", "callback_data": "ack:fam-1:20261219T100000Z"}]]
    if draft_id:
        rows.append([{"text": "📨 Ask hotel to adjust", "callback_data": f"approve:{draft_id}"}])
    rows.append(
        [{"text": "❌ Ignore", "callback_data": f"ignore:{draft_id or '20261219T100000Z'}"}]
    )
    return rows


def update(data: str, chat: str = CHAT, draft_id: str | None = "a1b2c3d4e5f6") -> dict:
    return {
        "update_id": 1,
        "callback_query": {
            "id": "cb-1",
            "data": data,
            "message": {
                "message_id": 77,
                "chat": {"id": int(chat)},
                "text": "⚠️ Road alert: Family trip\n\nSun 20 Dec: closed",
                "entities": [{"type": "bold", "offset": 3, "length": 23}],
                "reply_markup": {"inline_keyboard": keyboard(draft_id)},
            },
        },
    }


def webhook(svc, body, secret: str | None = SECRET) -> tuple[int, dict]:
    headers = {} if secret is None else {"x-telegram-bot-api-secret-token": secret}
    return call(svc, "POST /telegram/webhook", body, headers=headers)


@pytest.mark.parametrize("secret", [None, "", "wrong", SECRET + "x"])
def test_webhook_rejects_bad_secret(svc, secret):
    assert webhook(svc, update("approve:a1b2c3d4e5f6"), secret) == (401, {"error": "unauthorized"})
    assert svc.sent == [] and svc.telegram.answers == []
    assert svc.store.find_draft("a1b2c3d4e5f6").status == "PENDING"


def test_verify_webhook_header_case():
    assert verify_webhook({"X-Telegram-Bot-Api-Secret-Token": SECRET}, SECRET)
    assert not verify_webhook({"X-Telegram-Bot-Api-Secret-Token": SECRET}, "")


def test_ack(svc):
    assert webhook(svc, update("ack:fam-1:20261219T100000Z")) == (200, {"ok": True})
    assert svc.telegram.answers == [("cb-1", "Noted")]
    ((message, text, rows),) = svc.telegram.edits
    assert text.endswith("\n\n✅ Acknowledged") and message["message_id"] == 77
    assert [b["callback_data"] for row in rows for b in row] == [
        "approve:a1b2c3d4e5f6",
        "ignore:a1b2c3d4e5f6",
    ]


def test_approve_sends_once(svc):
    assert webhook(svc, update("approve:a1b2c3d4e5f6"))[0] == 200
    assert [d.draft_id for d in svc.sent] == ["a1b2c3d4e5f6"]
    assert svc.store.find_draft("a1b2c3d4e5f6").status == "SENT"
    assert svc.telegram.answers == [("cb-1", "Sent to the hotel")]
    ((_, text, rows),) = svc.telegram.edits
    assert text.endswith("📨 Sent to hotel")
    assert [b["callback_data"] for row in rows for b in row] == ["ack:fam-1:20261219T100000Z"]

    assert webhook(svc, update("approve:a1b2c3d4e5f6"))[0] == 200  # second tap: no-op
    assert len(svc.sent) == 1
    assert svc.telegram.answers[-1] == ("cb-1", "Already sent to the hotel")


def test_approve_failure_rolls_back(svc):
    def broken(draft):
        raise ses.SendError("SES says no")

    svc.send_draft = broken
    assert webhook(svc, update("approve:a1b2c3d4e5f6"))[0] == 200
    assert svc.store.find_draft("a1b2c3d4e5f6").status == "PENDING"
    assert "Couldn't send" in svc.telegram.answers[-1][1] and svc.telegram.edits == []


def test_buttons_only_work_in_the_trips_chat(svc):
    for data in ("approve:a1b2c3d4e5f6", "ignore:a1b2c3d4e5f6", "ack:fam-1:20261219T100000Z"):
        assert webhook(svc, update(data, chat="999"))[0] == 200
    assert svc.sent == [] and svc.telegram.edits == []
    assert svc.store.find_draft("a1b2c3d4e5f6").status == "PENDING"
    assert all("not for this chat" in text for _, text in svc.telegram.answers)


def test_ignore_draft_then_approve_does_nothing(svc):
    assert webhook(svc, update("ignore:a1b2c3d4e5f6"))[0] == 200
    assert svc.store.find_draft("a1b2c3d4e5f6").status == "IGNORED"
    ((_, text, rows),) = svc.telegram.edits
    assert text.endswith("\n\nIgnored") and rows == []
    webhook(svc, update("approve:a1b2c3d4e5f6"))
    assert svc.sent == [] and svc.telegram.answers[-1][1] == "You ignored this draft"


def test_ignore_after_sent_keeps_sent(svc):
    webhook(svc, update("approve:a1b2c3d4e5f6"))
    webhook(svc, update("ignore:a1b2c3d4e5f6"))
    assert svc.store.find_draft("a1b2c3d4e5f6").status == "SENT"
    assert svc.telegram.answers[-1][1] == "Already sent to the hotel"


def test_ignore_alert_without_draft(svc):
    assert webhook(svc, update("ignore:20261219T100000Z", draft_id=None))[0] == 200
    assert svc.telegram.answers == [("cb-1", "Ignored")]
    assert svc.telegram.edits[0][1].endswith("Ignored")


def test_webhook_always_200_after_auth(svc):
    svc.telegram = FakeTelegram(fail=True)
    assert webhook(svc, update("ack:fam-1:20261219T100000Z")) == (200, {"ok": True})
    assert webhook(svc, {"update_id": 2, "message": {"text": "/start"}}) == (200, {"ok": True})
    assert (
        call(
            svc, "POST /telegram/webhook", None, headers={"X-Telegram-Bot-Api-Secret-Token": SECRET}
        )[0]
        == 200
    )


def test_updated_message_is_idempotent():
    message = update("ack:fam-1:20261219T100000Z")["callback_query"]["message"]
    text, rows = updated_message(message, "✅ Acknowledged", ("ack:",))
    again = {**message, "text": text, "reply_markup": {"inline_keyboard": rows}}
    assert updated_message(again, "✅ Acknowledged", ("ack:",)) is None


# --- Telegram client + SES ------------------------------------------------------------------------


TOKEN = "123:SECRET-bot-token"


def test_telegram_api_errors_never_contain_the_token():
    def reply(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/bot{TOKEN}/answerCallbackQuery"
        return httpx.Response(400, json={"ok": False, "description": "query is too old"})

    api = TelegramApi(lambda: TOKEN, httpx.Client(transport=httpx.MockTransport(reply)))
    with pytest.raises(TelegramError) as error:
        api.answer("cb", "Noted")
    assert TOKEN not in str(error.value) and "query is too old" in str(error.value)

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"no route to {request.url}", request=request)

    api = TelegramApi(lambda: TOKEN, httpx.Client(transport=httpx.MockTransport(down)))
    with pytest.raises(TelegramError) as error:
        api.answer("cb", "Noted")
    assert TOKEN not in str(error.value) and error.value.__cause__ is None


def test_edit_ignores_not_modified_and_keeps_entities():
    seen = []

    def reply(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(400, json={"ok": False, "description": "message is not modified"})

    api = TelegramApi(lambda: TOKEN, httpx.Client(transport=httpx.MockTransport(reply)))
    message = update("ack:x:y")["callback_query"]["message"]
    api.edit(message, "new text", [])
    assert seen[0]["entities"] == message["entities"] and seen[0]["chat_id"] == int(CHAT)


class FakeSes:
    def __init__(self) -> None:
        self.calls = []

    def send_email(self, **kwargs):
        self.calls.append(kwargs)
        return {"MessageId": "m-1"}


def test_ses_send_draft(monkeypatch):
    client = FakeSes()
    assert ses.send_draft(DRAFT, sender="trip@agent.example", client=client) == "m-1"
    (sent,) = client.calls
    assert sent["FromEmailAddress"] == "trip@agent.example"
    assert sent["Destination"] == {"ToAddresses": ["frontdesk@hotel.example"]}
    assert sent["Content"]["Simple"]["Body"]["Text"]["Data"] == DRAFT.body


def test_ses_placeholder_recipient(monkeypatch):
    placeholder = DRAFT.model_copy(update={"to": "hotel@example.com"})
    monkeypatch.delenv("DEMO_HOTEL_EMAIL", raising=False)
    with pytest.raises(ses.SendError):
        ses.send_draft(placeholder, sender="a@b.example", client=FakeSes())
    monkeypatch.setenv("DEMO_HOTEL_EMAIL", "real@hotel.example")
    client = FakeSes()
    ses.send_draft(placeholder, sender="a@b.example", client=client)
    assert client.calls[0]["Destination"]["ToAddresses"] == ["real@hotel.example"]
    monkeypatch.delenv("SENDER_EMAIL", raising=False)
    with pytest.raises(ses.SendError):
        ses.send_draft(DRAFT, client=FakeSes())


# --- SES sandbox: unverified recipients --------------------------------------------------------


class SandboxSes:
    """A fake SESv2 client: only the addresses in ``verified`` are verified identities."""

    def __init__(self, verified: set[str] = frozenset()) -> None:
        self.verified, self.calls = set(verified), []

    def get_email_identity(self, EmailIdentity: str) -> dict:
        from botocore.exceptions import ClientError

        if EmailIdentity not in self.verified:
            raise ClientError({"Error": {"Code": "NotFoundException", "Message": "no"}}, "Get")
        return {"VerifiedForSendingStatus": True}

    def send_email(self, **kwargs):
        from botocore.exceptions import ClientError

        (to,) = kwargs["Destination"]["ToAddresses"]
        if to not in self.verified:
            message = f"Email address is not verified. The following identities failed: {to}"
            raise ClientError({"Error": {"Code": "MessageRejected", "Message": message}}, "Send")
        self.calls.append(kwargs)
        return {"MessageId": "m-1"}


def test_identity_status():
    client = SandboxSes({"ok@example.com", "example.org"})
    assert ses.identity_status("ok@example.com", client) == "verified"
    assert ses.identity_status("anyone@example.org", client) == "verified"  # verified domain
    assert ses.identity_status("nope@example.com", client) == "unverified"
    assert ses.identity_status("not an address", client) == "invalid"


def test_ses_rejection_is_a_distinct_error_and_hides_the_address():
    draft = DRAFT.model_copy(update={"to": "stranger@hotel.example"})
    with pytest.raises(ses.NotVerified) as raised:
        ses.send_draft(draft, sender="a@example.com", client=SandboxSes())
    assert "stranger" not in str(raised.value) and "stranger" not in repr(raised.value.__cause__)


def test_email_status_route(svc):
    svc.email_status = lambda address: ses.identity_status(address, SandboxSes({"ok@example.com"}))
    event = {
        "routeKey": "GET /email-status",
        "queryStringParameters": {"address": "ok@example.com"},
    }
    response = h.handler(event, None, svc)
    assert json.loads(response["body"]) == {"status": "verified"}
    event["queryStringParameters"] = {"address": "x@example.com"}
    assert json.loads(h.handler(event, None, svc)["body"]) == {"status": "unverified"}
    event["queryStringParameters"] = {}
    assert h.handler(event, None, svc)["statusCode"] == 400


def test_create_trip_reports_the_hotel_email_status(svc):
    svc.email_status = lambda address: ses.identity_status(address, SandboxSes({"ok@example.com"}))
    unverified = call(svc, "POST /trips", {**NEW_TRIP, "hotel_email": "who@example.com"})
    assert unverified[0] == 201 and unverified[1]["hotel_email_status"] == "unverified"
    verified = call(svc, "POST /trips", {**NEW_TRIP, "hotel_email": "ok@example.com"})
    assert verified[1]["hotel_email_status"] == "verified"
    assert call(svc, "POST /trips", NEW_TRIP)[1]["hotel_email_status"] is None

    def down(address):
        raise RuntimeError("SES unreachable")

    svc.email_status = down
    status, body = call(svc, "POST /trips", {**NEW_TRIP, "hotel_email": "ok@example.com"})
    assert status == 201 and body["hotel_email_status"] == "unknown"  # the trip is still created


def test_create_trip_with_no_monitored_day_is_422(svc):
    off = {**NEW_TRIP, "days": [{"date": "2026-12-26", "segment_ids": [], "activity": "Mussoorie"}]}
    status, body = call(svc, "POST /trips", off)
    assert status == 422 and "isn't covered yet" in body["error"]
    mixed = {
        **NEW_TRIP,
        "days": [
            *NEW_TRIP["days"],
            {"date": "2026-12-28", "segment_ids": [], "activity": "Shimla"},
        ],
    }
    status, body = call(svc, "POST /trips", mixed)
    assert status == 201 and body["days"][-1]["segment_ids"] == []


def test_approve_to_an_unverified_address_marks_the_draft_failed(svc):
    def send(draft):
        return ses.send_draft(draft, sender="a@example.com", client=SandboxSes())

    svc.send_draft = send
    assert webhook(svc, update("approve:a1b2c3d4e5f6"))[0] == 200
    draft = svc.store.find_draft("a1b2c3d4e5f6")
    assert draft.status == "FAILED" and draft.status_reason == ses.NOT_VERIFIED_REASON
    assert "verified" in svc.telegram.answers[-1][1]
    ((_, text, rows),) = svc.telegram.edits
    assert text.endswith("⚠️ Couldn't send: this address isn't verified in demo mode")
    assert [b["callback_data"] for row in rows for b in row] == ["ack:fam-1:20261219T100000Z"]

    assert webhook(svc, update("approve:a1b2c3d4e5f6"))[0] == 200  # a second tap does not resend
    assert svc.store.find_draft("a1b2c3d4e5f6").status == "FAILED"
    assert svc.telegram.answers[-1][1] == "This email couldn't be sent"


def test_failed_draft_shows_in_the_timeline_with_its_reason(svc):
    assert svc.store.set_draft_status(DRAFT, "FAILED", expect="PENDING", reason="because")
    _, body = call(svc, "GET /trips/{trip_id}/timeline", path={"trip_id": "fam-1"})
    (draft,) = body["drafts"]
    assert draft["status"] == "FAILED" and draft["status_reason"] == "because"


# --- the wizard's "Start watching" body --------------------------------------------------------

# What the live wizard sent for Delhi→Manali 26–28 Dec, then Shimla, Kasol, Bir, and Delhi on
# 1 Jan 2027 (4x4, no chat id or hotel email): parsed days sent back with the parser-only
# "places" and "note" fields. It was refused with "invalid request body".
WIZARD_BODY = {
    "label": "Delhi to Manali, Himachal tour",
    "vehicle": "4x4",
    "start_date": "2026-12-26",
    "days": [
        {
            "date": "2026-12-26",
            "places": ["Delhi", "Manali"],
            "segment_ids": ["DEL-CHD", "CHD-MANDI", "MANDI-KUL", "KUL-MNL"],
            "note": None,
            "activity": "Drive Delhi to Manali",
        },
        {
            "date": "2026-12-27",
            "places": ["Solang"],
            "segment_ids": ["MNL-SOL"],
            "note": None,
            "activity": "Solang",
        },
        {
            "date": "2026-12-29",
            "places": ["Shimla"],
            "segment_ids": [],
            "note": "Not on a monitored route",
            "activity": "Shimla",
        },
        {
            "date": "2026-12-30",
            "places": ["Kasol"],
            "segment_ids": [],
            "note": "Not on a monitored route",
            "activity": "Kasol",
        },
        {
            "date": "2026-12-31",
            "places": ["Bir"],
            "segment_ids": [],
            "note": "Not on a monitored route",
            "activity": "Bir",
        },
        {
            "date": "2027-01-01",
            "places": ["Delhi"],
            "segment_ids": ["KUL-MNL", "MANDI-KUL", "CHD-MANDI", "DEL-CHD"],
            "note": None,
            "activity": "Back to Delhi",
        },
    ],
}


def test_create_trip_accepts_the_wizards_body_with_parser_fields(svc):
    status, body = call(svc, "POST /trips", {**WIZARD_BODY, "chat_id": "", "hotel_email": ""})
    assert status == 201, body
    assert body["trip"]["chat_id"] is None and body["trip"]["hotel_email"] is None
    assert body["trip"]["end_date"] == "2027-01-01"  # the year rolls over
    stored = svc.store.get_trip_days(body["trip"]["trip_id"])
    assert [len(d.segment_ids) for d in stored] == [4, 1, 0, 0, 0, 4]
    assert all("note" not in d and "places" not in d for d in body["days"])  # never stored


def test_create_trip_blank_optionals_are_null(svc):
    status, body = call(svc, "POST /trips", {**NEW_TRIP, "chat_id": "  ", "hotel_email": ""})
    assert status == 201 and body["trip"]["chat_id"] is None and body["hotel_email_status"] is None


def test_create_trip_validation_error_names_the_field_and_reason(svc):
    bad = {**WIZARD_BODY, "days": [{**WIZARD_BODY["days"][0], "segment_ids": ["ROHTANG"]}]}
    status, body = call(svc, "POST /trips", {**bad, "hotel_email": "nope"})
    assert status == 422
    assert "days.0.segment_ids.0" in body["error"] and "hotel_email" in body["error"]
    assert {d["loc"] for d in body["details"]} >= {"days.0.segment_ids.0", "hotel_email"}
