"""Amazon SES (v2) sending for approved hotel Drafts.

SES starts in sandbox mode: sender and recipient must both be verified identities until
production access is granted (scripts/ses_verify.py creates them).
"""

import os
from typing import Any

from shared import config
from shared.schemas import Draft

SENDER_ENV = "SENDER_EMAIL"
HOTEL_EMAIL_ENV = "DEMO_HOTEL_EMAIL"
PLACEHOLDER_DOMAIN = "@example.com"  # agent/pipeline.HOTEL_EMAIL_PLACEHOLDER


class SendError(RuntimeError):
    pass


def recipient(draft: Draft) -> str:
    """draft.to, unless it is the agent's placeholder: then DEMO_HOTEL_EMAIL."""
    if not draft.to.endswith(PLACEHOLDER_DOMAIN):
        return draft.to
    fallback = os.environ.get(HOTEL_EMAIL_ENV, "").strip()
    if not fallback:
        raise SendError("the draft has no real hotel address and DEMO_HOTEL_EMAIL is not set")
    return fallback


def send_draft(draft: Draft, *, sender: str | None = None, client: Any = None) -> str:
    """Send an approved Draft as a plain-text email; returns the SES MessageId."""
    sender = sender or os.environ.get(SENDER_ENV, "").strip()
    if not sender:
        raise SendError("SENDER_EMAIL is not set")
    if client is None:
        import boto3

        client = boto3.client("sesv2", region_name=config.REGION)
    response = client.send_email(
        FromEmailAddress=sender,
        Destination={"ToAddresses": [recipient(draft)]},
        ReplyToAddresses=[sender],
        Content={
            "Simple": {
                "Subject": {"Data": draft.subject, "Charset": "UTF-8"},
                "Body": {"Text": {"Data": draft.body, "Charset": "UTF-8"}},
            }
        },
    )
    return str(response["MessageId"])
