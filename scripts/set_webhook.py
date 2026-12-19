#!/usr/bin/env python3
"""Point the Telegram bot at the deployed webhook: setWebhook with the generated secret_token
and allowed_updates [callback_query, message], then print getWebhookInfo. The bot token
(TELEGRAM_BOT_TOKEN, else Secrets Manager) and the secret are never printed.

    AWS_PROFILE=ppb python scripts/set_webhook.py
"""

import os
import sys

import httpx
from _common import client, config, secret, stack_outputs

API = "https://api.telegram.org"
ALLOWED_UPDATES = ["callback_query", "message"]


def webhook_params(url: str, secret_token: str) -> dict:
    return {
        "url": url,
        "secret_token": secret_token,
        "allowed_updates": ALLOWED_UPDATES,
        "drop_pending_updates": True,
        "max_connections": 10,
    }


def call(token: str, method: str, **params) -> dict:
    try:
        response = httpx.post(f"{API}/bot{token}/{method}", json=params, timeout=15)
    except httpx.HTTPError as exc:  # its text contains the URL, i.e. the token
        raise SystemExit(f"{method} failed: {type(exc).__name__}") from None
    data = response.json()
    if not data.get("ok"):
        raise SystemExit(f"{method} failed: {data.get('description', response.status_code)}")
    return data["result"]


def main() -> int:
    secrets = client("secretsmanager")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() or secret(
        config.TELEGRAM_TOKEN_SECRET, secrets
    )
    url = stack_outputs("PpbApi")["WebhookUrl"]
    call(
        token, "setWebhook", **webhook_params(url, secret(config.TELEGRAM_WEBHOOK_SECRET, secrets))
    )
    info = call(token, "getWebhookInfo")
    shown = {
        k: info.get(k)
        for k in (
            "url",
            "has_custom_certificate",
            "pending_update_count",
            "max_connections",
            "allowed_updates",
            "last_error_date",
            "last_error_message",
        )
    }
    for key, value in shown.items():
        print(f"{key:24} {value}")
    return 0 if info.get("url") == url else 1


if __name__ == "__main__":
    sys.exit(main())
