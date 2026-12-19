"""Bedrock AgentCore Runtime entrypoint for the Pahadi Plan B agent (owner: @A).

Local run (from repo root):  python -m agent.app   → serves POST :8080/invocations, GET /ping
    curl -s localhost:8080/invocations -H 'content-type: application/json' \\
         -d @shared/fixtures/new_items.json
"""

import logging

from bedrock_agentcore.runtime import BedrockAgentCoreApp

from shared.schemas import AgentPayload

logger = logging.getLogger(__name__)

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload: dict) -> dict:
    """Handle one AgentPayload from the collector (or replay) for a single trip.

    TODO(@A), roughly:
      1. Load Trip + TripDays (tools.get_trip / tools.get_trip_days).
      2. Turn ``new_items`` with matched segments into RoadSignals (LLM extraction via Strands,
         tools.save_signals), then pull recent signals + weather per trip segment.
      3. Score each segment (agent.scoring.segment_risk) → bands via shared.schemas.band_for.
      4. Compare with the previous Decision; if any band changed, write alert_text + plan_b,
         save the Decision, alert on Telegram, and optionally create a PENDING hotel Draft.
      5. If ``replay`` is true, run the same flow but tag outputs so the demo can be reset.
    """
    request = AgentPayload.model_validate(payload)
    logger.info(
        "trip=%s new_items=%d replay=%s", request.trip_id, len(request.new_items), request.replay
    )
    return {"status": "todo"}


if __name__ == "__main__":
    app.run()
