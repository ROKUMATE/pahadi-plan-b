#!/usr/bin/env python3
"""Exercise the AgentCore Browser tool once, in the cloud.

Fetches the corridor's Google News queries, takes the newest item (title and link only: the feed
has no article text, so ``summary`` is None), and sends it alone to the deployed agent runtime.
Extraction then has to call ``read_article``, which opens the link in an AgentCore cloud browser
session. Prints what the run did (articles opened, how the item was classified) and the browser
sessions AgentCore lists afterwards.

    AWS_PROFILE=ppb python scripts/browser_check.py [--trip fam-manali-dec26]

The run is a normal agent run: if the item is a real road report that changes the trip's bands,
a Telegram alert goes to the demo chat. Run scripts/demo_reset.py afterwards.
"""

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta

from _common import client, config

from collector.feeds import news
from collector.handler import AgentCoreInvoker
from shared.schemas import AgentPayload

BROWSER_ID = "aws.browser.v1"  # AgentCore's built-in browser


def newest_news_item(now: datetime):
    items = []
    for query in news.QUERIES:
        items += news.parse(news.fetch(query), now)
    return max(items, key=lambda i: i.published, default=None)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--trip", default="fam-manali-dec26")
    args = ap.parse_args()

    now = datetime.now(UTC)
    item = newest_news_item(now)
    if item is None:
        print("no recent corridor news item to test with (Google News returned none in 48 h)")
        return 3
    print(f"item: {item.title[:100]!r} ({item.published:%Y-%m-%d %H:%M} UTC), summary=None")

    invoker = AgentCoreInvoker()
    payload = AgentPayload(trip_id=args.trip, new_items=[item], trigger="news")
    started = datetime.now(UTC)
    response = invoker.client.invoke_agent_runtime(
        agentRuntimeArn=invoker.runtime_arn,
        runtimeSessionId=f"ppb-browser-check-{started:%Y%m%d%H%M%S}-{'0' * 16}",
        contentType="application/json",
        accept="application/json",
        payload=payload.model_dump_json().encode(),
    )
    report = json.loads(response["response"].read())
    print(f"runtime status: {response.get('statusCode')}")
    print(f"articles_opened: {report['articles_opened']}  items_kept: {report['items_kept']}")
    for outcome in report["items"]:
        verdict = {True: "road-status report", False: "not a report", None: "error"}[
            outcome["is_report"]
        ]
        print(f"classified: {verdict} (signals: {outcome['signals']}): {outcome['reason'][:140]}")
    for err in report["errors"]:
        print(f"error: {err[:200]}")

    agentcore = client("bedrock-agentcore")
    listed = agentcore.list_browser_sessions(browserIdentifier=BROWSER_ID, maxResults=10)
    recent = [
        s
        for s in listed.get("items", [])
        if s.get("createdAt") and s["createdAt"] >= started - timedelta(minutes=2)
    ]
    print(f"browser sessions started since the invoke: {len(recent)}")
    for s in recent:
        print(f"  {s.get('sessionId')}  status={s.get('status')}  created={s.get('createdAt')}")
    return 0 if report["articles_opened"] >= 1 else 1


if __name__ == "__main__":
    print(f"region {config.REGION}")
    sys.exit(main())
