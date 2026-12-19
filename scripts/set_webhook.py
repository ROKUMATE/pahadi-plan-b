#!/usr/bin/env python3
"""Point the Telegram bot at the deployed webhook: setWebhook with the generated secret_token
and allowed_updates [callback_query, message], then print getWebhookInfo. The bot token
(TELEGRAM_BOT_TOKEN, else Secrets Manager) and the secret are never printed.

    AWS_PROFILE=ppb python scripts/set_webhook.py            # register the webhook
    AWS_PROFILE=ppb python scripts/set_webhook.py --delete   # remove it; button taps stop arriving
    AWS_PROFILE=ppb python scripts/set_webhook.py --status   # show what Telegram has registered
"""

import argparse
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


def show(info: dict) -> None:
    for key in (
        "url",
        "has_custom_certificate",
        "pending_update_count",
        "max_connections",
        "allowed_updates",
        "last_error_date",
        "last_error_message",
    ):
        print(f"{key:24} {info.get(key)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--delete", action="store_true", help="remove the webhook")
    mode.add_argument("--status", action="store_true", help="only print getWebhookInfo")
    args = parser.parse_args(argv)

    secrets = client("secretsmanager")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() or secret(
        config.TELEGRAM_TOKEN_SECRET, secrets
    )
    if args.delete:
        call(token, "deleteWebhook", drop_pending_updates=True)
        info = call(token, "getWebhookInfo")
        show(info)
        return 0 if not info.get("url") else 1
    if args.status:
        show(call(token, "getWebhookInfo"))
        return 0
    url = stack_outputs("PpbApi")["WebhookUrl"]
    call(
        token, "setWebhook", **webhook_params(url, secret(config.TELEGRAM_WEBHOOK_SECRET, secrets))
    )
    info = call(token, "getWebhookInfo")
    show(info)
    return 0 if info.get("url") == url else 1


if __name__ == "__main__":
    sys.exit(main())
