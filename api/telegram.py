"""Telegram webhook side: verify the webhook, handle the inline buttons the agent sends.

Buttons (callback_data, built by agent/notify.py):
    ack:<trip_id>:<decision ts>   → "Noted", message gets "✅ Acknowledged"
    approve:<draft_id>            → email the hotel draft via SES, draft SENT, "📨 Sent to hotel"
                                    (a second tap is a no-op: the PENDING→SENT claim is atomic)
    ignore:<draft_id | ts>        → draft IGNORED if it is one, message gets "Ignored"

Only the chat the trip belongs to may press a trip's buttons. The bot token (Secrets Manager
config.TELEGRAM_TOKEN_SECRET) is part of every Bot API URL, so it never reaches logs or errors.
"""

import hmac
import json
import logging
import re
from collections.abc import Callable
from typing import Any

import httpx

from api.ses import NOT_VERIFIED_REASON, NotVerified
from shared import config
from shared.schemas import Draft
from shared.store import Store

logger = logging.getLogger(__name__)
for _noisy in ("httpx", "httpcore"):  # their INFO logs print request URLs, i.e. the bot token
    logging.getLogger(_noisy).setLevel(logging.WARNING)

API_BASE = "https://api.telegram.org"
TIMEOUT_S = 5
SECRET_HEADER = "x-telegram-bot-api-secret-token"
DRAFT_ID = re.compile(r"^[0-9a-f]{12}$")

ACKNOWLEDGED = "✅ Acknowledged"
SENT_TO_HOTEL = "📨 Sent to hotel"
FAILED_NOT_VERIFIED = "⚠️ Couldn't send: this address isn't verified in demo mode"
IGNORED = "Ignored"

_secret_cache: dict[str, str] = {}


class TelegramError(RuntimeError):
    """A failed Bot API call. Never contains the token."""


def read_secret(name: str, client: Any = None) -> str:
    """A Secrets Manager string (or the "token" key of a JSON secret), cached per container."""
    if name not in _secret_cache:
        if client is None:
            import boto3

            client = boto3.client("secretsmanager", region_name=config.REGION)
        value = client.get_secret_value(SecretId=name)["SecretString"].strip()
        if value.startswith("{"):
            value = str(json.loads(value).get("token", "")).strip()
        if not value:
            raise TelegramError(f"secret {name} is empty")
        _secret_cache[name] = value
    return _secret_cache[name]


def verify_webhook(headers: dict[str, str], expected: str) -> bool:
    """Constant-time check of X-Telegram-Bot-Api-Secret-Token (header names in any case)."""
    got = next((v for k, v in (headers or {}).items() if k.lower() == SECRET_HEADER), None)
    return bool(got) and bool(expected) and hmac.compare_digest(got, expected)


class TelegramApi:
    def __init__(self, token: Callable[[], str], client: httpx.Client | None = None) -> None:
        self._token, self._client = token, client

    def call(self, method: str, **params: Any) -> dict:
        client = self._client or httpx.Client(timeout=TIMEOUT_S)
        try:
            response = client.post(f"{API_BASE}/bot{self._token()}/{method}", json=params)
        except httpx.HTTPError as exc:  # its text carries the URL: drop the chain
            raise TelegramError(f"{method} failed: {type(exc).__name__}") from None
        finally:
            if self._client is None:
                client.close()
        try:
            data = response.json()
        except ValueError:
            data = {}
        if response.status_code != 200 or not data.get("ok"):
            description = str(data.get("description", "no description"))[:200]
            raise TelegramError(f"{method} failed: HTTP {response.status_code}: {description}")
        return data.get("result") or {}

    def answer(self, callback_id: str, text: str) -> None:
        self.call("answerCallbackQuery", callback_query_id=callback_id, text=text)

    def edit(self, message: dict, text: str, keyboard: list[list[dict]]) -> None:
        params: dict[str, Any] = {
            "chat_id": message["chat"]["id"],
            "message_id": message["message_id"],
            "text": text,
            "reply_markup": {"inline_keyboard": keyboard},
            "disable_web_page_preview": True,
        }
        if message.get("entities"):  # appending keeps every existing offset valid
            params["entities"] = message["entities"]
        try:
            self.call("editMessageText", **params)
        except TelegramError as exc:
            if "message is not modified" not in str(exc):
                raise


def updated_message(
    message: dict, status: str, drop: tuple[str, ...]
) -> tuple[str, list[list[dict]]] | None:
    """The message text with ``status`` appended once and the buttons whose callback_data starts
    with any of ``drop`` removed; None if nothing would change (or there is no text to edit)."""
    text = message.get("text")
    if not text:
        return None
    new_text = text if status in text else f"{text}\n\n{status}"
    old_rows = (message.get("reply_markup") or {}).get("inline_keyboard", [])
    rows = [
        [b for b in row if not str(b.get("callback_data", "")).startswith(drop)] for row in old_rows
    ]
    rows = [row for row in rows if row]
    if new_text == text and rows == old_rows:
        return None
    return new_text, rows


class CallbackHandler:
    """One callback_query → store + SES + Telegram side effects. Returns an outcome label."""

    def __init__(
        self, store: Store, telegram: TelegramApi, send_draft: Callable[[Draft], str]
    ) -> None:
        self.store, self.telegram, self.send_draft = store, telegram, send_draft

    def __call__(self, query: dict) -> str:
        data = str(query.get("data", ""))
        action, _, rest = data.partition(":")
        message = query.get("message") or {}
        chat_id = str((message.get("chat") or {}).get("id", ""))
        handlers = {"ack": self.ack, "approve": self.approve, "ignore": self.ignore}
        if action not in handlers or not rest:
            self.telegram.answer(query["id"], "Unknown button")
            return "unknown"
        return handlers[action](query["id"], rest, message, chat_id)

    def _chat_allowed(self, trip_id: str, chat_id: str) -> bool:
        trip = self.store.get_trip(trip_id)
        return trip is not None and trip.chat_id is not None and str(trip.chat_id) == chat_id

    def _update(self, message: dict, status: str, drop: tuple[str, ...]) -> None:
        change = updated_message(message, status, drop)
        if change is not None:
            self.telegram.edit(message, *change)

    def ack(self, callback_id: str, rest: str, message: dict, chat_id: str) -> str:
        trip_id, _, _ts = rest.rpartition(":")
        if not self._chat_allowed(trip_id, chat_id):
            self.telegram.answer(callback_id, "This alert is not for this chat")
            return "ack:forbidden"
        self.telegram.answer(callback_id, "Noted")
        self._update(message, ACKNOWLEDGED, ("ack:",))
        return "ack"

    def approve(self, callback_id: str, draft_id: str, message: dict, chat_id: str) -> str:
        draft = self.store.find_draft(draft_id)
        if draft is None:
            self.telegram.answer(callback_id, "This draft no longer exists")
            return "approve:missing"
        if not self._chat_allowed(draft.trip_id, chat_id):
            self.telegram.answer(callback_id, "This draft is not for this chat")
            return "approve:forbidden"
        if draft.status == "SENT":
            self.telegram.answer(callback_id, "Already sent to the hotel")
            self._update(message, SENT_TO_HOTEL, ("approve:", "ignore:"))
            return "approve:already-sent"
        if draft.status == "IGNORED":
            self.telegram.answer(callback_id, "You ignored this draft")
            return "approve:ignored"
        if draft.status == "FAILED":
            self.telegram.answer(callback_id, "This email couldn't be sent")
            self._update(message, FAILED_NOT_VERIFIED, ("approve:", "ignore:"))
            return "approve:already-failed"
        if not self.store.set_draft_status(draft, "SENT", expect="PENDING"):
            self.telegram.answer(callback_id, "Already handled")  # a concurrent tap won
            return "approve:race"
        try:
            ses_id = self.send_draft(draft)
        except NotVerified:
            # Retrying cannot help: the address has to be verified first. Say so, and keep the
            # reason on the draft so the dashboard timeline shows it.
            logger.warning("draft %s not sent: recipient not verified in SES", draft.draft_id)
            self.store.set_draft_status(draft, "FAILED", expect="SENT", reason=NOT_VERIFIED_REASON)
            self.telegram.answer(callback_id, "Couldn't send: address not verified (demo mode)")
            self._update(message, FAILED_NOT_VERIFIED, ("approve:", "ignore:"))
            return "approve:not-verified"
        except Exception:
            logger.exception("sending draft %s failed", draft.draft_id)
            self.store.set_draft_status(draft, "PENDING", expect="SENT")
            self.telegram.answer(callback_id, "Couldn't send the email. Try again in a bit.")
            return "approve:failed"
        logger.info("draft %s sent (SES %s)", draft.draft_id, ses_id)
        self.telegram.answer(callback_id, "Sent to the hotel")
        self._update(message, SENT_TO_HOTEL, ("approve:", "ignore:"))
        return "approve:sent"

    def ignore(self, callback_id: str, target: str, message: dict, chat_id: str) -> str:
        draft = self.store.find_draft(target) if DRAFT_ID.match(target) else None
        if draft is not None:
            if not self._chat_allowed(draft.trip_id, chat_id):
                self.telegram.answer(callback_id, "This draft is not for this chat")
                return "ignore:forbidden"
            if draft.status == "SENT":
                self.telegram.answer(callback_id, "Already sent to the hotel")
                return "ignore:already-sent"
            self.store.set_draft_status(draft, "IGNORED", expect="PENDING")
        self.telegram.answer(callback_id, "Ignored")
        self._update(message, IGNORED, ("ack:", "approve:", "ignore:"))
        return "ignore:draft" if draft is not None else "ignore:alert"


def handle_update(update: dict, handle_callback: Callable[[dict], str]) -> str:
    """Dispatch one webhook update; only callback queries do anything for now."""
    if "callback_query" in update:
        return handle_callback(update["callback_query"])
    kind = next((k for k in update if k != "update_id"), "empty")
    return f"skipped:{kind}"
