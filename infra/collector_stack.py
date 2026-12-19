"""Collector Lambda + EventBridge Scheduler tick (pause it with -c scheduleEnabled=false)."""

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_scheduler as scheduler
from aws_cdk import aws_scheduler_targets as targets
from constructs import Construct

from bundling import python_code
from shared import config
from shared.keys import BUCKET_ENV, TABLE_NAME_ENV

TICK_MINUTES = 30


def context_flag(value: object, default: bool) -> bool:
    """CDK context from the CLI arrives as a string ("false"); from cdk.json as a bool."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in ("false", "0", "no", "off")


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
        region, account = self.region, self.account

        self.function = lambda_.Function(
            self,
            "Function",
            description="Pahadi Plan B collector: feeds + weather tick, and demo replays",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="collector.handler.handler",
            code=python_code(["shared", "collector", "replay"], "collector/requirements.txt"),
            timeout=Duration.minutes(3),
            memory_size=512,
            retry_attempts=0,  # async invokes (API replay): a retry would alert twice
            environment={
                TABLE_NAME_ENV: table.table_name,
                BUCKET_ENV: bucket.bucket_name,
                config.REGION_ENV: config.REGION,
            },
            log_group=logs.LogGroup(
                self,
                "Logs",
                retention=logs.RetentionDays.TWO_WEEKS,
                removal_policy=RemovalPolicy.DESTROY,
            ),
        )
        table.grant_read_write_data(self.function)
        bucket.grant_put(self.function)  # raw feed snapshots
        self.function.add_to_role_policy(
            iam.PolicyStatement(
                sid="ReadAgentArn",
                actions=["ssm:GetParameter"],
                resources=[f"arn:aws:ssm:{region}:{account}:parameter{config.AGENT_ARN_PARAM}"],
            )
        )
        runtimes = f"arn:aws:bedrock-agentcore:{region}:{account}:runtime/*"
        self.function.add_to_role_policy(
            iam.PolicyStatement(
                sid="InvokeAgent",
                actions=["bedrock-agentcore:InvokeAgentRuntime"],
                resources=[runtimes, f"{runtimes}/runtime-endpoint/*"],
            )
        )

        enabled = context_flag(self.node.try_get_context("scheduleEnabled"), default=True)
        self.schedule = scheduler.Schedule(
            self,
            "Tick",
            description=f"Collector tick every {TICK_MINUTES} minutes",
            schedule=scheduler.ScheduleExpression.rate(Duration.minutes(TICK_MINUTES)),
            target=targets.LambdaInvoke(
                self.function,
                input=scheduler.ScheduleTargetInput.from_object({"source": "schedule"}),
                retry_attempts=0,  # the next tick comes soon enough
            ),
            enabled=enabled,
        )
        CfnOutput(self, "FunctionName", value=self.function.function_name)
        CfnOutput(self, "ScheduleName", value=self.schedule.schedule_name)
        CfnOutput(self, "ScheduleEnabled", value=str(enabled).lower())
