#!/usr/bin/env python3
"""CDK app wiring. All stacks live in shared.config.REGION (PPB_REGION, default us-east-1).

cd infra && npx aws-cdk@2 synth          # or: deploy --all --require-approval never
-c scheduleEnabled=false                 # pause the collector tick
-c senderEmail=... -c hotelEmail=...     # SES addresses for the API (or SENDER_EMAIL /
                                         # DEMO_HOTEL_EMAIL in the environment)
"""

import os
import sys
from pathlib import Path

import aws_cdk as cdk

# Stacks import shared.keys (env var / attribute names) from the repo root.
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from agent_stack import AgentStack  # noqa: E402
from api_stack import ApiStack  # noqa: E402
from collector_stack import CollectorStack  # noqa: E402
from core_stack import CoreStack  # noqa: E402
from shared import config  # noqa: E402


def build(app: cdk.App) -> dict[str, cdk.Stack]:
    # Region is pinned by shared.config (PPB_REGION, default us-east-1), never CDK_DEFAULT_REGION:
    # the CDK CLI fills that from the AWS profile, which may point at another region.
    env = cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=config.REGION)

    core = CoreStack(app, "PpbCore", env=env)
    agent = AgentStack(app, "PpbAgent", table=core.table, bucket=core.bucket, env=env)
    collector = CollectorStack(app, "PpbCollector", table=core.table, bucket=core.bucket, env=env)
    api = ApiStack(
        app,
        "PpbApi",
        table=core.table,
        bucket=core.bucket,
        collector_function=collector.function,
        env=env,
    )

    # Deploy order: core → agent → collector → api. The collector reads the agent runtime ARN
    # from SSM at run time; the api invokes the collector for replays.
    for stack in (agent, collector, api):
        stack.add_stack_dependency(core)
    collector.add_stack_dependency(agent)
    api.add_stack_dependency(collector)

    cdk.Tags.of(app).add("project", "pahadi-plan-b")
    return {"core": core, "agent": agent, "collector": collector, "api": api}


if __name__ == "__main__":
    app = cdk.App()
    build(app)
    app.synth()
