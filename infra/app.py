#!/usr/bin/env python3
"""CDK app wiring (owner: @B). Should not need edits: change the stacks, not this file.

cd infra && cdk synth        # or: cdk deploy --all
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

app = cdk.App()
# Region is pinned by shared.config (PPB_REGION, default us-east-1), never CDK_DEFAULT_REGION:
# the CDK CLI fills that from the AWS profile, which may point at another region.
env = cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=config.REGION)

core = CoreStack(app, "PpbCore", env=env)
agent = AgentStack(app, "PpbAgent", table=core.table, bucket=core.bucket, env=env)
collector = CollectorStack(app, "PpbCollector", table=core.table, bucket=core.bucket, env=env)
api = ApiStack(app, "PpbApi", table=core.table, bucket=core.bucket, env=env)

# Deploy order: core → agent → collector/api (they read the agent runtime ARN from SSM).
for stack in (agent, collector, api):
    stack.add_stack_dependency(core)
collector.add_stack_dependency(agent)
api.add_stack_dependency(agent)

cdk.Tags.of(app).add("project", "pahadi-plan-b")
app.synth()
