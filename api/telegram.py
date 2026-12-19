"""Telegram Bot API helpers (owner: @B). Stubs only.

Bot token lives in Secrets Manager under "ppb/telegram-bot-token"; never in env files or git.
"""


def get_bot_token() -> str:
    """Read (and cache per container) the bot token from Secrets Manager."""
    raise NotImplementedError


def verify_webhook(headers: dict[str, str]) -> bool:
    """Check X-Telegram-Bot-Api-Secret-Token against the secret set via setWebhook."""
    raise NotImplementedError


def send_message(chat_id: str, text: str, *, buttons: list[list[dict]] | None = None) -> int:
    """POST sendMessage; ``buttons`` is an inline keyboard. Returns Telegram's message_id."""
    raise NotImplementedError


def handle_update(update: dict) -> None:
    """Handle one webhook update.

    TODO(@B): "/start <trip_id>" links chat_id to the Trip; "/status" replies with the latest
    Decision; inline-button callbacks approve/ignore a Draft.
    """
    raise NotImplementedError
