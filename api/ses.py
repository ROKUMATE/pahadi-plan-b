"""Amazon SES sending for approved Drafts (owner: @B). Stubs only.

SES starts in sandbox mode: both sender and recipient must be verified identities until
production access is granted, so verify demo addresses early.
"""

from shared.schemas import Draft


def send_draft(draft: Draft, *, sender: str) -> str:
    """Send an approved Draft as a plain-text email; returns the SES MessageId."""
    raise NotImplementedError
