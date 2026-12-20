"""Bedrock AgentCore Runtime entrypoint for the Pahadi Plan B agent.

In the cloud, AgentCore calls ``invoke`` with one AgentPayload (from the collector or replay) and
the pipeline runs against DynamoDB + Telegram. From the repo root:

    python -m agent.app                       # serve POST :8080/invocations, GET /ping (container)
    python -m agent.app --local --payload shared/fixtures/new_items.json \\
        [--notify print|telegram] [--browser] [--demo-dates]   # one run against .local/

Env: EXTRACT_MODEL_ID, PLAN_MODEL_ID (see agent/pipeline.py), PPB_REGION, USE_BROWSER (cloud
default "true"), TELEGRAM_BOT_TOKEN / DEMO_CHAT_ID / DEMO_HOTEL_EMAIL for demos.
"""

import argparse
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from bedrock_agentcore.runtime import BedrockAgentCoreApp

from agent import pipeline
from agent.notify import TelegramNotifier, make_notifier
from shared.schemas import AgentPayload
from shared.store import LOCAL_DIR, DynamoStore, LocalStore

logger = logging.getLogger(
    "agent.app"
)  # not __name__: under `python -m agent.app` that is __main__


def _log_to_stdout() -> None:
    """Send INFO from the ``agent`` loggers to stdout, which AgentCore ships to CloudWatch.
    The runtime only configures its own logger, so without this our INFO lines are dropped."""
    agent_logger = logging.getLogger("agent")
    if agent_logger.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    agent_logger.addHandler(handler)
    agent_logger.setLevel(logging.INFO)
    agent_logger.propagate = False


app = BedrockAgentCoreApp()


def _store() -> DynamoStore:
    return DynamoStore.from_env()


def _notifier() -> TelegramNotifier:
    return TelegramNotifier()


def _use_browser() -> bool:
    return os.environ.get("USE_BROWSER", "true").strip().lower() in ("1", "true", "yes")


@app.entrypoint
def invoke(payload: dict) -> dict:
    """Run the pipeline for one AgentPayload; returns the RunReport as JSON."""
    request = AgentPayload.model_validate(payload)
    logger.info(
        "trip=%s trigger=%s new_items=%d", request.trip_id, request.trigger, len(request.new_items)
    )
    report = pipeline.run(
        request, _store(), _notifier(), datetime.now(UTC), use_browser=_use_browser()
    )
    return report.model_dump(mode="json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve the agent, or run one payload locally.")
    parser.add_argument("--local", action="store_true", help="run once against .local/ and exit")
    parser.add_argument("--payload", type=Path, help="AgentPayload JSON file (with --local)")
    parser.add_argument("--notify", choices=["print", "telegram"], default="print")
    parser.add_argument("--browser", action="store_true", help="let extraction read articles")
    parser.add_argument("--demo-dates", action="store_true", help="shift the trip to start today")
    args = parser.parse_args(argv)
    if not args.local:
        _log_to_stdout()
        app.run()
        return 0
    if args.payload is None:
        parser.error("--local needs --payload <file>")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    payload = AgentPayload.model_validate_json(args.payload.read_bytes())
    report = pipeline.run(
        payload,
        LocalStore(LOCAL_DIR, demo_dates=args.demo_dates),
        make_notifier(args.notify),
        datetime.now(UTC),
        use_browser=args.browser,
    )
    print(pipeline.format_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
