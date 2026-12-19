"""Scheduled collector Lambda (owner: @B)."""

from aws_cdk import Stack
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_s3 as s3
from constructs import Construct


class CollectorStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        table: dynamodb.ITable,
        bucket: s3.IBucket,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)
        self.table = table
        self.bucket = bucket

        # TODO(@B):
        #  - lambda_.Function, Python 3.12, arm64, handler "collector.handler.handler".
        #    Asset = repo root bundled with only shared/ + collector/ and
        #    `pip install -r collector/requirements.txt -t /asset-output`.
        #  - env {PPB_TABLE, PPB_BUCKET} (shared.keys names) + PPB_AGENT_ARN from
        #    ssm.StringParameter.value_for_string_parameter(self, core_stack.AGENT_ARN_PARAM).
        #  - events.Rule(schedule=Schedule.rate(Duration.minutes(15))) → the function.
        #  - Grants: table read/write, bucket write, bedrock-agentcore:InvokeAgentRuntime.
