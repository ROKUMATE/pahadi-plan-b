#!/usr/bin/env python3
"""Create SES email identities for SENDER_EMAIL and DEMO_HOTEL_EMAIL (skipped if present) and
print their verification status. SES sandbox: both must be verified before the API can email.

    AWS_PROFILE=ppb SENDER_EMAIL=... DEMO_HOTEL_EMAIL=... python scripts/ses_verify.py [--wait]
"""

import argparse
import os
import sys
import time

from _common import client, config


def ensure_identity(ses, address: str) -> str:
    """Create the identity if missing; returns its VerifiedForSendingStatus as a word."""
    try:
        found = ses.get_email_identity(EmailIdentity=address)
    except ses.exceptions.NotFoundException:
        ses.create_email_identity(EmailIdentity=address)
        return "PENDING (verification email sent just now)"
    return "VERIFIED" if found.get("VerifiedForSendingStatus") else "PENDING"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--wait", action="store_true", help="poll until both are verified")
    parser.add_argument("--timeout", type=int, default=900, help="seconds to wait (with --wait)")
    args = parser.parse_args(argv)
    addresses = {
        env: os.environ.get(env, "").strip() for env in ("SENDER_EMAIL", "DEMO_HOTEL_EMAIL")
    }
    missing = [env for env, value in addresses.items() if not value]
    if missing:
        parser.error(f"set {' and '.join(missing)}")
    ses = client("sesv2")
    deadline = time.monotonic() + args.timeout
    while True:
        statuses = {env: ensure_identity(ses, a) for env, a in addresses.items()}
        for env, status in statuses.items():
            print(f"{env:17} {addresses[env]:40} {status}")
        done = all(s == "VERIFIED" for s in statuses.values())
        if done or not args.wait or time.monotonic() > deadline:
            break
        print("waiting for the verification links to be clicked...", flush=True)
        time.sleep(15)
    account = ses.get_account()
    sandbox = "sandbox" if not account.get("ProductionAccessEnabled") else "production"
    print(f"SES account in {config.REGION}: {sandbox}, sending enabled={account['SendingEnabled']}")
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
