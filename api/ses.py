"""Amazon SES (v2) sending for approved hotel Drafts.

SES starts in sandbox mode: sender and recipient must both be verified identities until
production access is granted (scripts/ses_verify.py creates them).
"""

import os
import re
from typing import Any

from shared import config
from shared.schemas import Draft

SENDER_ENV = "SENDER_EMAIL"
HOTEL_EMAIL_ENV = "DEMO_HOTEL_EMAIL"
PLACEHOLDER_DOMAIN = "@example.com"  # agent/pipeline.HOTEL_EMAIL_PLACEHOLDER


class SendError(RuntimeError):
    pass


class NotVerified(SendError):
    """SES refused the message: in sandbox mode it only sends to verified addresses."""


# Shown to the user (Telegram, dashboard). Plain words, no address.
NOT_VERIFIED_REASON = "this address isn't verified in demo mode"


def recipient(draft: Draft) -> str:
    """draft.to, unless it is the agent's placeholder: then DEMO_HOTEL_EMAIL."""
    if not draft.to.endswith(PLACEHOLDER_DOMAIN):
        return draft.to
    fallback = os.environ.get(HOTEL_EMAIL_ENV, "").strip()
    if not fallback:
        raise SendError("the draft has no real hotel address and DEMO_HOTEL_EMAIL is not set")
    return fallback


_ADDRESS = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _verified(client: Any, identity: str) -> bool:
    from botocore.exceptions import ClientError

    try:
        return bool(
            client.get_email_identity(EmailIdentity=identity).get("VerifiedForSendingStatus")
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "NotFoundException":
            return False
        raise


def identity_status(address: str, client: Any = None) -> str:
    """ "verified", "unverified" or "invalid" for a recipient, from SES (never sends anything).

    Verified if the address, or its whole domain, is a verified SES identity. Creating
    identities (which emails the address) is deliberately not done here: only scripts/ses_verify.py
    does that, for the two demo addresses.
    """
    address = address.strip()
    if not _ADDRESS.match(address) or len(address) > 254:
        return "invalid"
    if client is None:
        import boto3

        client = boto3.client("sesv2", region_name=config.REGION)
    domain = address.rsplit("@", 1)[1]
    return "verified" if _verified(client, address) or _verified(client, domain) else "unverified"


def _rejected_as_unverified(exc: Exception) -> bool:
    error = getattr(exc, "response", {}).get("Error", {})
    text = f"{error.get('Code', '')} {error.get('Message', '')}".lower()
    return "messagerejected" in text and ("not verified" in text or "unverified" in text)


def send_draft(draft: Draft, *, sender: str | None = None, client: Any = None) -> str:
    """Send an approved Draft as a plain-text email; returns the SES MessageId."""
    sender = sender or os.environ.get(SENDER_ENV, "").strip()
    if not sender:
        raise SendError("SENDER_EMAIL is not set")
    if client is None:
        import boto3

        client = boto3.client("sesv2", region_name=config.REGION)
    try:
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
    except Exception as exc:
        if _rejected_as_unverified(exc):
            raise NotVerified(NOT_VERIFIED_REASON) from None  # the message names the address
        raise
    return str(response["MessageId"])
