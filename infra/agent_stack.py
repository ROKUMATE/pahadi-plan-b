"""AgentCore Runtime for the agent (owner: @A — the only infra/ file @A owns)."""

from aws_cdk import Stack
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_s3 as s3
from constructs import Construct


class AgentStack(Stack):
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

        # TODO(@A):
        #  - ecr_assets.DockerImageAsset(directory=<repo root>, file="agent/Dockerfile",
        #    platform=Platform.LINUX_ARM64, exclude=["web", "**/cdk.out", ".venv", ".git"]).
        #  - Execution role: table read/write, bucket read/write, bedrock:InvokeModel*,
        #    secretsmanager:GetSecretValue on core_stack.TELEGRAM_SECRET_NAME, ECR pull, logs.
        #  - aws_bedrockagentcore.CfnRuntime from that image, env {PPB_TABLE, PPB_BUCKET}
        #    (names from shared.keys.TABLE_NAME_ENV / BUCKET_ENV).
        #  - ssm.StringParameter(parameter_name=core_stack.AGENT_ARN_PARAM, value=<runtime ARN>)
        #    so collector/api can invoke the runtime without editing infra/app.py.
