"""HTTP API Lambda (API Gateway HTTP API, payload format 2.0): trips, timeline, replay, and the
Telegram webhook. Routes are documented in docs/api.md.

Lambda handler string: ``api.handler.handler``. Services (store, Telegram, SES, Lambda client)
are built lazily once per container; tests pass their own ``Services``.
"""

import base64
import json
import logging
import os
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from functools import partial
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from api import ses
from api.parse import (
    TEXT_MAX_CHARS,
    NotCovered,
    ParseError,
    ParseUnavailable,
    not_covered_message,
    parse_itinerary,
)
from api.telegram import CallbackHandler, TelegramApi, handle_update, read_secret, verify_webhook
from shared import config
from shared.schemas import Decision, Draft, RunRecord, SegmentId, Trip, TripDay, Vehicle
from shared.store import DynamoStore, Store

logger = logging.getLogger(__name__)

COLLECTOR_FUNCTION_ENV = "COLLECTOR_FUNCTION"
TIMELINE_LIMIT = 50
JSON_HEADERS = {"content-type": "application/json"}


@dataclass
class Services:
    store: Store
    telegram: TelegramApi
    send_draft: Callable[[Draft], str]
    lambda_client: Any
    webhook_secret: Callable[[], str]
    collector_function: str
    bedrock: Any = None  # bedrock-runtime client, built on first use (itinerary parser)
    email_status: Callable[[str], str] = (
        ses.identity_status
    )  # "verified" | "unverified" | "invalid"


_services: Services | None = None


def default_services() -> Services:
    global _services
    if _services is None:
        import boto3

        secrets_client = boto3.client("secretsmanager", region_name=config.REGION)
        _services = Services(
            store=DynamoStore.from_env(),
            telegram=TelegramApi(
                partial(read_secret, config.TELEGRAM_TOKEN_SECRET, secrets_client)
            ),
            send_draft=ses.send_draft,
            lambda_client=boto3.client("lambda", region_name=config.REGION),
            webhook_secret=partial(read_secret, config.TELEGRAM_WEBHOOK_SECRET, secrets_client),
            collector_function=os.environ.get(COLLECTOR_FUNCTION_ENV, ""),
        )
    return _services


# --- request bodies -----------------------------------------------------------------------------


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewDay(_Body):
    date: date
    segment_ids: list[SegmentId] = Field(max_length=8)  # [] = not on a monitored route
    activity: str = Field(min_length=1, max_length=300)
    # Parser-only fields from POST /trips/parse. A client may send a parsed day back as it got it:
    # they are accepted and dropped, never stored.
    places: list[str] | None = Field(default=None, exclude=True)
    note: str | None = Field(default=None, exclude=True)


class NewTrip(_Body):
    label: str = Field(min_length=1, max_length=120)
    vehicle: Vehicle
    start_date: date
    days: list[NewDay] = Field(min_length=1, max_length=30)
    chat_id: str | None = Field(default=None, max_length=40)
    hotel_email: str | None = Field(default=None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

    @field_validator("chat_id", "hotel_email", mode="before")
    @classmethod
    def _blank_is_none(cls, value: Any) -> Any:
        """An empty form field means "not set": "" and "  " become None."""
        return None if isinstance(value, str) and not value.strip() else value


class ParseRequest(_Body):
    text: str = Field(min_length=1, max_length=TEXT_MAX_CHARS)


class ReplayRequest(_Body):
    trip_id: str = Field(min_length=1, max_length=64)


class HttpError(Exception):
    def __init__(self, status: int, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.status, self.message, self.details = status, message, details


# --- helpers -------------------------------------------------------------------------------------


def respond(status: int, body: Any) -> dict:
    return {"statusCode": status, "headers": JSON_HEADERS, "body": json.dumps(body, default=str)}


def _raw_body(event: dict) -> str:
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    return body


def _parse(model: type[BaseModel], event: dict) -> Any:
    try:
        return model.model_validate_json(_raw_body(event) or "{}")
    except ValidationError as exc:
        details = [
            {"loc": ".".join(str(p) for p in e["loc"]), "msg": e["msg"]} for e in exc.errors()
        ]
        # Name the failing fields: "days.3.segment_ids: Input should be ..." (first three).
        shown = "; ".join(f"{d['loc'] or 'body'}: {d['msg']}" for d in details[:3])
        more = f" (+{len(details) - 3} more)" if len(details) > 3 else ""
        raise HttpError(422, f"invalid request body: {shown}{more}", details) from None


def _trip_or_404(store: Store, trip_id: str) -> Trip:
    trip = store.get_trip(trip_id)
    if trip is None:
        raise HttpError(404, f"trip {trip_id!r} not found")
    return trip


def new_trip_id(label: str) -> str:
    """Readable and unguessable enough, short enough for Telegram's 64-byte callback data."""
    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:24].strip("-") or "trip"
    return f"{slug}-{secrets.token_hex(3)}"


# --- routes --------------------------------------------------------------------------------------


def create_trip(event: dict, svc: Services) -> dict:
    body: NewTrip = _parse(NewTrip, event)
    dates = [d.date for d in body.days]
    if len(set(dates)) != len(dates):
        raise HttpError(400, "days must have distinct dates")
    if min(dates) < body.start_date:
        raise HttpError(400, "a day is before start_date")
    if not any(d.segment_ids for d in body.days):
        raise HttpError(422, not_covered_message([]), {"coverage": "none", "places": []})
    trip = Trip(
        trip_id=new_trip_id(body.label),
        chat_id=body.chat_id,
        vehicle=body.vehicle,
        start_date=body.start_date,
        end_date=max(dates),
        label=body.label,
        hotel_email=body.hotel_email,
    )
    days = [
        TripDay(trip_id=trip.trip_id, date=d.date, segment_ids=d.segment_ids, activity=d.activity)
        for d in sorted(body.days, key=lambda d: d.date)
    ]
    svc.store.put_trip(trip, days)
    return respond(
        201,
        {
            "trip": trip.model_dump(mode="json"),
            "days": [d.model_dump(mode="json") for d in days],
            # None when there is no hotel email. "unverified": SES (sandbox) won't send to it.
            "hotel_email_status": _email_status(svc, trip.hotel_email),
        },
    )


def _email_status(svc: Services, address: str | None) -> str | None:
    if not address:
        return None
    try:
        return svc.email_status(address)
    except Exception:  # never fail a trip because SES could not be asked
        logger.exception("could not check the SES identity")
        return "unknown"


def email_status(event: dict, svc: Services) -> dict:
    """Is this address a verified SES identity? Read-only: it never sends or verifies anything."""
    address = ((event.get("queryStringParameters") or {}).get("address") or "").strip()
    if not address:
        raise HttpError(400, "address is required")
    return respond(200, {"status": _email_status(svc, address)})


def parse_trip(event: dict, svc: Services) -> dict:
    """Propose trip days from pasted text. Nothing is stored: the UI confirms, then POST /trips."""
    body: ParseRequest = _parse(ParseRequest, event)
    if not body.text.strip():
        raise HttpError(400, "invalid request body", [{"loc": "text", "msg": "text is empty"}])
    if svc.bedrock is None:
        import boto3

        svc.bedrock = boto3.client("bedrock-runtime", region_name=config.REGION)
    try:
        parsed = parse_itinerary(svc.bedrock, body.text)
    except NotCovered as exc:
        raise HttpError(422, str(exc), {"coverage": "none", "places": exc.places}) from None
    except ParseError as exc:
        raise HttpError(422, str(exc)) from None
    except ParseUnavailable:
        raise HttpError(502, "the itinerary reader is unavailable, try again") from None
    return respond(200, parsed.model_dump(mode="json"))


def get_trip(event: dict, svc: Services) -> dict:
    trip = _trip_or_404(svc.store, event["pathParameters"]["trip_id"])
    latest = svc.store.latest_decision(trip.trip_id)
    return respond(
        200,
        {
            "trip": trip.model_dump(mode="json"),
            "days": [d.model_dump(mode="json") for d in svc.store.get_trip_days(trip.trip_id)],
            "latest_decision": latest.model_dump(mode="json") if latest else None,
        },
    )


_KIND_RANK = {"run": 0, "decision": 1, "draft": 2}  # tie-break for entries sharing an instant


def merge_timeline(runs: list[RunRecord], decisions: list[Decision], drafts: list[Draft]) -> list:
    """Runs, decisions and drafts as flat dicts with ``kind`` and ``at``, newest first."""
    entries = [{"kind": "run", **r.model_dump(mode="json")} for r in runs]
    entries += [{"kind": "decision", **d.model_dump(mode="json")} for d in decisions]
    entries += [
        {"kind": "draft", "at": d.created_at.isoformat(), **d.model_dump(mode="json")}
        for d in drafts
    ]
    stamp = {id(e): e["at"] for e in entries}
    return sorted(
        entries,
        key=lambda e: (datetime.fromisoformat(stamp[id(e)]), _KIND_RANK[e["kind"]]),
        reverse=True,
    )


def get_timeline(event: dict, svc: Services) -> dict:
    trip = _trip_or_404(svc.store, event["pathParameters"]["trip_id"])
    decisions = svc.store.list_decisions(trip.trip_id, TIMELINE_LIMIT)
    drafts = svc.store.list_drafts(trip.trip_id)
    runs = svc.store.list_runs(trip.trip_id, TIMELINE_LIMIT)
    return respond(
        200,
        {
            "trip_id": trip.trip_id,
            "entries": merge_timeline(runs, decisions, drafts)[:TIMELINE_LIMIT],
            "decisions": [d.model_dump(mode="json") for d in decisions],
            "drafts": [d.model_dump(mode="json") for d in drafts],
        },
    )


def start_replay(event: dict, svc: Services) -> dict:
    body: ReplayRequest = _parse(ReplayRequest, event)
    _trip_or_404(svc.store, body.trip_id)
    if not svc.collector_function:
        raise HttpError(503, "replay is not configured (COLLECTOR_FUNCTION)")
    svc.lambda_client.invoke(  # async: the agent run outlasts API Gateway's 30 s limit
        FunctionName=svc.collector_function,
        InvocationType="Event",
        Payload=json.dumps({"mode": "replay", "trip_id": body.trip_id}).encode("utf-8"),
    )
    return respond(202, {"status": "accepted", "trip_id": body.trip_id})


def telegram_webhook(event: dict, svc: Services) -> dict:
    if not verify_webhook(event.get("headers") or {}, svc.webhook_secret()):
        return respond(401, {"error": "unauthorized"})
    try:  # from here on always 200, or Telegram retries the same update for hours
        update = json.loads(_raw_body(event) or "{}")
        outcome = handle_update(update, CallbackHandler(svc.store, svc.telegram, svc.send_draft))
        logger.info("telegram update %s: %s", update.get("update_id"), outcome)
    except Exception:
        logger.exception("telegram update failed")
    return respond(200, {"ok": True})


ROUTES: dict[str, Callable[[dict, Services], dict]] = {
    "POST /trips": create_trip,
    "POST /trips/parse": parse_trip,
    "GET /email-status": email_status,
    "GET /trips/{trip_id}": get_trip,
    "GET /trips/{trip_id}/timeline": get_timeline,
    "POST /replay": start_replay,
    "POST /telegram/webhook": telegram_webhook,
}


def handler(event: dict, context: object, svc: Services | None = None) -> dict:
    """Route an API Gateway v2 event by its routeKey."""
    logging.getLogger().setLevel(logging.INFO)
    route = ROUTES.get(event.get("routeKey", ""))
    if route is None:
        return respond(404, {"error": "no such route"})
    try:
        return route(event, svc or default_services())
    except HttpError as exc:
        body = {"error": exc.message}
        if exc.details is not None:
            body["details"] = exc.details
        return respond(exc.status, body)
    except Exception:
        logger.exception("unhandled error on %s", event.get("routeKey"))
        return respond(500, {"error": "internal error"})
