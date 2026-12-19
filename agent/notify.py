"""Alert channels: PrintNotifier (CLI and tests) and TelegramNotifier.

Both render the same message from ``build_message``: Telegram HTML (every dynamic string
escaped) plus an inline keyboard. Button callbacks are handled later by api/:

    ✅ Got it               -> ack:<trip_id>:<decision ts>
    📨 Ask hotel to adjust  -> approve:<draft_id>          (only when there is a draft)
    ❌ Ignore               -> ignore:<draft_id or decision ts>

The bot token comes from env TELEGRAM_BOT_TOKEN, else Secrets Manager. It is part of the API URL,
so it must never reach logs or exception text: httpx's request logging is turned down and
request errors are re-raised without the URL.
"""

import html
import json
import logging
import os
import re
import sys
from datetime import UTC
from typing import Any, TextIO

import httpx

from shared import config
from shared.corridor import SEGMENTS
from shared.schemas import Decision, Draft, Trip

TOKEN_ENV = "TELEGRAM_BOT_TOKEN"
CHAT_ENV = "DEMO_CHAT_ID"
TELEGRAM_SECRET_NAME = "ppb/telegram-bot-token"  # must match infra/core_stack.TELEGRAM_SECRET_NAME
API_BASE = "https://api.telegram.org"
TIMEOUT_S = 10
MAX_TEXT = 4096  # Telegram's message limit
MAX_CALLBACK_BYTES = 64  # Telegram's callback_data limit
PLAN_B_MAX_CHARS = 1500

BAND_ICON = {"red": "🔴", "amber": "🟠", "green": "🟢"}
BAND_WORD = {"red": "avoid", "amber": "caution", "green": "clear"}

for _noisy in ("httpx", "httpcore"):  # their INFO logs print request URLs, i.e. the bot token
    logging.getLogger(_noisy).setLevel(logging.WARNING)


class TelegramError(RuntimeError):
    """A failed sendMessage. The message never contains the bot token."""


def decision_ts(decision: Decision) -> str:
    """Compact UTC stamp used in callback data, e.g. 20261219T101042Z."""
    return decision.at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def keyboard(trip: Trip, decision: Decision, draft: Draft | None) -> list[list[dict[str, str]]]:
    ts = decision_ts(decision)
    rows = [[{"text": "✅ Got it", "callback_data": f"ack:{trip.trip_id}:{ts}"}]]
    if draft is not None:
        rows.append(
            [{"text": "📨 Ask hotel to adjust", "callback_data": f"approve:{draft.draft_id}"}]
        )
    rows.append(
        [{"text": "❌ Ignore", "callback_data": f"ignore:{draft.draft_id if draft else ts}"}]
    )
    for row in rows:
        for button in row:
            if len(button["callback_data"].encode("utf-8")) > MAX_CALLBACK_BYTES:
                raise ValueError(f"callback_data over 64 bytes: {button['callback_data']!r}")
    return rows


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def message_html(trip: Trip, decision: Decision, draft: Draft | None) -> str:
    esc = html.escape
    bad = [s["id"] for s in SEGMENTS if decision.bands.get(s["id"], "green") != "green"]
    names = {s["id"]: s["name"] for s in SEGMENTS}
    lines = [f"⚠️ <b>Road alert: {esc(trip.label)}</b>", ""]
    lines.append(esc(decision.alert_text or "Road conditions on your route have changed."))
    if decision.plan_b:
        lines += ["", "<b>Plan B</b>", esc(_shorten(decision.plan_b, PLAN_B_MAX_CHARS))]
    if bad:
        lines += ["", "<b>Segments</b>"]
        lines += [
            f"{BAND_ICON[decision.bands[s]]} {esc(names[s])}: {BAND_WORD[decision.bands[s]]}"
            for s in bad
        ]
    if draft is not None:
        lines += [
            "",
            f"📨 I drafted a note to {esc(draft.to)} asking to adjust your booking. "
            "Nothing is sent unless you tap “Ask hotel to adjust”.",
        ]
    lines += ["", "<i>Advisory only. Follow police and district administration instructions.</i>"]
    text = "\n".join(lines)
    if len(text) > MAX_TEXT:  # can't happen with the caps above; never cut inside a tag
        raise ValueError(f"message is {len(text)} characters")
    return text


def build_message(
    chat_id: str, trip: Trip, decision: Decision, draft: Draft | None
) -> dict[str, Any]:
    """The sendMessage request body (pure: no network, no token)."""
    return {
        "chat_id": chat_id,
        "text": message_html(trip, decision, draft),
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
        "reply_markup": {"inline_keyboard": keyboard(trip, decision, draft)},
    }


def plain_text(html_text: str) -> str:
    return html.unescape(re.sub(r"</?[bi]>", "", html_text))


class PrintNotifier:
    """Prints exactly what Telegram would receive (text + buttons)."""

    def __init__(self, out: TextIO | None = None) -> None:
        self.out = out
        self.sent: list[dict[str, Any]] = []

    def alert(self, trip: Trip, decision: Decision, draft: Draft | None) -> None:
        message = build_message(trip.chat_id or "<chat>", trip, decision, draft)
        self.sent.append(message)
        out = self.out or sys.stdout
        print("--- Telegram message (print mode) ---", file=out)
        print(plain_text(message["text"]), file=out)
        buttons = [b for row in message["reply_markup"]["inline_keyboard"] for b in row]
        labels = "  ".join(f"[{b['text']} → {b['callback_data']}]" for b in buttons)
        print(f"buttons: {labels}", file=out)
        print("-------------------------------------", file=out)


class TelegramNotifier:
    def __init__(
        self,
        token: str | None = None,
        chat_id: str | None = None,
        client: httpx.Client | None = None,
        secrets: Any = None,
    ) -> None:
        self._token, self._chat_id = token, chat_id
        self._client, self._secrets = client, secrets

    @property
    def secrets(self) -> Any:
        if self._secrets is None:
            import boto3

            self._secrets = boto3.client("secretsmanager", region_name=config.REGION)
        return self._secrets

    def token(self) -> str:
        if self._token is None:
            value = os.environ.get(TOKEN_ENV, "").strip()
            if not value:
                raw = self.secrets.get_secret_value(SecretId=TELEGRAM_SECRET_NAME)["SecretString"]
                value = raw.strip()
                if value.startswith("{"):  # also accept {"token": "..."}
                    value = str(json.loads(value).get("token", "")).strip()
            if not value:
                raise TelegramError("no Telegram bot token (env or Secrets Manager)")
            self._token = value
        return self._token

    def chat_id_for(self, trip: Trip) -> str:
        chat = os.environ.get(CHAT_ENV, "").strip() or self._chat_id or trip.chat_id
        if not chat:
            raise TelegramError(f"no chat_id for {trip.trip_id}: send /start or set {CHAT_ENV}")
        return chat

    def alert(self, trip: Trip, decision: Decision, draft: Draft | None) -> int:
        """Send the alert; returns Telegram's message_id."""
        body = build_message(self.chat_id_for(trip), trip, decision, draft)
        client = self._client or httpx.Client(timeout=TIMEOUT_S)
        try:
            response = client.post(f"{API_BASE}/bot{self.token()}/sendMessage", json=body)
        except httpx.HTTPError as exc:  # its text/request carry the URL: drop the chain
            raise TelegramError(f"Telegram request failed: {type(exc).__name__}") from None
        finally:
            if self._client is None:
                client.close()
        try:
            data = response.json()
        except ValueError:
            data = {}
        if response.status_code != 200 or not data.get("ok"):
            description = str(data.get("description", "no description"))[:200]
            raise TelegramError(
                f"Telegram sendMessage failed: HTTP {response.status_code}: {description}"
            )
        return int(data["result"]["message_id"])


def make_notifier(kind: str) -> PrintNotifier | TelegramNotifier:
    if kind == "print":
        return PrintNotifier()
    if kind == "telegram":
        return TelegramNotifier()
    raise ValueError(f"unknown notifier {kind!r}")
