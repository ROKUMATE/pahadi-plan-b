"""Notifier tests: message shape, HTML escaping, callback limits, and the bot token never leaking.

Telegram is faked with httpx.MockTransport (no network).
"""

import io
import json
import logging
import re
from datetime import UTC, date, datetime

import httpx
import pytest

from agent import notify
from agent.notify import PrintNotifier, TelegramError, TelegramNotifier, build_message
from shared.schemas import Decision, Draft, Trip

TOKEN = "123456:SECRET-token-value"
AT = datetime(2026, 12, 19, 10, 10, 42, tzinfo=UTC)
TRIP = Trip(
    trip_id="fam-manali-dec26",
    chat_id="100000001",
    vehicle="2wd",
    start_date=date(2026, 12, 19),
    end_date=date(2026, 12, 22),
    label="Family <winter> trip & co",
)
DECISION = Decision(
    trip_id=TRIP.trip_id,
    at=AT,
    segment_risks={"MNL-SOL": 0.1, "SOL-ATS": 0.45, "ATN-SIS": 0.74},
    bands={"MNL-SOL": "green", "SOL-ATS": "amber", "ATN-SIS": "red"},
    changed=True,
    alert_text="Sun 20 Dec, Atal Tunnel (N) → Sissu: road <closed> & 4x4 only",
    plan_b="Stay in Manali; visit Solang Nala instead.",
    why=["ATN-SIS: closed"],
)
DRAFT = Draft(
    draft_id="a1b2c3d4e5f6",
    trip_id=TRIP.trip_id,
    to="hotel@example.com",
    subject="s",
    body="b",
    status="PENDING",
    created_at=AT,
)


def callbacks(message: dict) -> list[str]:
    return [b["callback_data"] for row in message["reply_markup"]["inline_keyboard"] for b in row]


def test_message_shape_with_draft():
    message = build_message("42", TRIP, DECISION, DRAFT)
    assert message["chat_id"] == "42" and message["parse_mode"] == "HTML"
    assert callbacks(message) == [
        "ack:fam-manali-dec26:20261219T101042Z",
        "approve:a1b2c3d4e5f6",
        "ignore:a1b2c3d4e5f6",
    ]
    labels = [b["text"] for row in message["reply_markup"]["inline_keyboard"] for b in row]
    assert labels == ["✅ Got it", "📨 Ask hotel to adjust", "❌ Ignore"]
    assert "🔴 Atal Tunnel (N) → Sissu: avoid" in message["text"]
    assert "🟠 Solang → Atal Tunnel (S): caution" in message["text"]
    assert "0.74" not in message["text"]  # no risk scores in what the family reads
    assert "Manali → Solang Nala" not in message["text"]  # green segments are not listed
    assert "hotel@example.com" in message["text"]


def test_message_without_draft_has_no_approve_button():
    message = build_message("42", TRIP, DECISION, None)
    assert callbacks(message) == [
        "ack:fam-manali-dec26:20261219T101042Z",
        "ignore:20261219T101042Z",
    ]
    assert "drafted a note" not in message["text"]


def test_dynamic_text_is_html_escaped():
    text = build_message("42", TRIP, DECISION, DRAFT)["text"]
    assert "Family &lt;winter&gt; trip &amp; co" in text
    assert "road &lt;closed&gt; &amp; 4x4 only" in text
    assert "<closed>" not in text and "<winter>" not in text
    tags = set(re.findall(r"</?([a-z]+)>", text))
    assert tags <= {"b", "i"}  # only our own markup survives


def test_callback_data_over_64_bytes_is_rejected():
    long_trip = TRIP.model_copy(update={"trip_id": "t" * 60})
    with pytest.raises(ValueError, match="64 bytes"):
        build_message("42", long_trip, DECISION.model_copy(update={"trip_id": "t" * 60}), None)


def test_print_notifier_shows_text_and_buttons():
    out = io.StringIO()
    PrintNotifier(out).alert(TRIP, DECISION, DRAFT)
    printed = out.getvalue()
    assert "Road alert: Family <winter> trip & co" in printed  # unescaped for the terminal
    assert "[📨 Ask hotel to adjust → approve:a1b2c3d4e5f6]" in printed


# --- TelegramNotifier over a mocked HTTP transport ------------------------------------------------


def telegram(handler, **kwargs) -> TelegramNotifier:
    return TelegramNotifier(
        token=TOKEN, client=httpx.Client(transport=httpx.MockTransport(handler)), **kwargs
    )


def test_send_posts_to_bot_api_with_demo_chat_override(monkeypatch):
    monkeypatch.setenv("DEMO_CHAT_ID", "999")
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})

    assert telegram(handler).alert(TRIP, DECISION, DRAFT) == 77
    (request,) = seen
    assert request.url.path == f"/bot{TOKEN}/sendMessage"
    body = json.loads(request.content)
    assert body["chat_id"] == "999" and body["parse_mode"] == "HTML"
    assert body["reply_markup"]["inline_keyboard"][1][0]["callback_data"] == "approve:a1b2c3d4e5f6"


def test_trip_chat_is_used_without_override(monkeypatch):
    monkeypatch.delenv("DEMO_CHAT_ID", raising=False)
    seen = []

    def handler(request):
        seen.append(json.loads(request.content)["chat_id"])
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    telegram(handler).alert(TRIP, DECISION, None)
    assert seen == ["100000001"]

    with pytest.raises(TelegramError, match="no chat_id"):
        telegram(handler).alert(TRIP.model_copy(update={"chat_id": None}), DECISION, None)


def test_token_never_leaks_into_logs_or_errors(monkeypatch, caplog):
    monkeypatch.setenv("DEMO_CHAT_ID", "999")
    caplog.set_level(logging.DEBUG)  # everything, including httpx/httpcore if they logged

    def ok(request):
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    def unauthorized(request):
        return httpx.Response(401, json={"ok": False, "description": "Unauthorized"})

    def network_down(request):
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    telegram(ok).alert(TRIP, DECISION, None)
    with pytest.raises(TelegramError) as api_error:
        telegram(unauthorized).alert(TRIP, DECISION, None)
    assert str(api_error.value) == "Telegram sendMessage failed: HTTP 401: Unauthorized"
    with pytest.raises(TelegramError) as net_error:
        telegram(network_down).alert(TRIP, DECISION, None)
    assert net_error.value.__cause__ is None and net_error.value.__suppress_context__

    for text in (caplog.text, str(api_error.value), str(net_error.value)):
        assert TOKEN not in text and "SECRET-token" not in text
    assert logging.getLogger("httpx").level == logging.WARNING


class FakeSecrets:
    def __init__(self, value: str) -> None:
        self.value, self.calls = value, []

    def get_secret_value(self, SecretId: str) -> dict:
        self.calls.append(SecretId)
        return {"SecretString": self.value}


@pytest.mark.parametrize("stored", [TOKEN, json.dumps({"token": TOKEN})])
def test_token_from_secrets_manager(monkeypatch, stored):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    secrets = FakeSecrets(stored)
    notifier = TelegramNotifier(secrets=secrets)
    assert notifier.token() == TOKEN and notifier.token() == TOKEN
    assert secrets.calls == [notify.TELEGRAM_SECRET_NAME]  # fetched once


def test_env_token_wins_over_secrets(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "env-token")
    assert TelegramNotifier(secrets=FakeSecrets("other")).token() == "env-token"


def test_make_notifier():
    assert isinstance(notify.make_notifier("print"), PrintNotifier)
    assert isinstance(notify.make_notifier("telegram"), TelegramNotifier)
    with pytest.raises(ValueError):
        notify.make_notifier("pigeon")
