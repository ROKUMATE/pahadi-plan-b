"""Scheduled collector Lambda (owner: @B). Stubs only.

Lambda handler string: ``collector.handler.handler`` (asset root = repo root, containing only
shared/ and collector/ plus dependencies; see README "Imports & packaging").
"""

from shared.schemas import AgentPayload, FeedItem


def handler(event: dict, context: object) -> dict:
    """EventBridge-scheduled entrypoint (e.g. every 15 min).

    TODO(@B):
      1. Call each feed module's ``fetch()`` (collector.feeds.*) → FeedItems with
         matched_segments filled via shared.corridor.match_segments.
      2. Drop already-seen items via ``dedupe``; archive raw items to S3 (env PPB_BUCKET).
      3. For each active trip whose TripDays touch any matched segment, build an
         AgentPayload and ``invoke_agent`` it.
      4. Return counts for logs, e.g. {"fetched": n, "new": m, "invoked": k}.
    """
    raise NotImplementedError


def dedupe(items: list[FeedItem]) -> list[FeedItem]:
    """Keep only items not seen before.

    Conditional put of PK=keys.seen_pk(item.item_id), SK=keys.meta_sk() with a ``ttl`` a few
    days out; items whose put fails the condition are duplicates.
    """
    raise NotImplementedError


def payloads_for_active_trips(items: list[FeedItem]) -> list[AgentPayload]:
    """Group new items into one AgentPayload per active trip they are relevant to.

    Items with no matched segments (e.g. general weather) may still go to every active trip.
    """
    raise NotImplementedError


def invoke_agent(payload: AgentPayload) -> None:
    """Invoke the AgentCore runtime with ``payload.model_dump(mode="json")``.

    Runtime ARN comes from an env var set by CollectorStack (see infra/agent_stack.py TODO).
    """
    raise NotImplementedError
