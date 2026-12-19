"""Shared stateful resources (owner: @B): the single table, the bucket, the Telegram secret."""

from aws_cdk import CfnOutput, RemovalPolicy, Stack
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_secretsmanager as secretsmanager
from constructs import Construct

from shared.keys import PK_ATTR, SK_ATTR, TTL_ATTR

TELEGRAM_SECRET_NAME = "ppb/telegram-bot-token"
# AgentStack writes the AgentCore runtime ARN here; Collector/Api stacks read it.
AGENT_ARN_PARAM = "/ppb/agent-runtime-arn"


class CoreStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.table = dynamodb.Table(
            self,
            "Table",
            partition_key=dynamodb.Attribute(name=PK_ATTR, type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name=SK_ATTR, type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute=TTL_ATTR,
            removal_policy=RemovalPolicy.DESTROY,
        )

        self.bucket = s3.Bucket(
            self,
            "Bucket",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            auto_delete_objects=True,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # Created with a random placeholder value. Set the real token once, by hand:
        #   aws secretsmanager put-secret-value --secret-id ppb/telegram-bot-token \
        #       --secret-string '<token from @BotFather>'
        self.telegram_secret = secretsmanager.Secret(
            self,
            "TelegramBotToken",
            secret_name=TELEGRAM_SECRET_NAME,
            description="Telegram bot token for Pahadi Plan B (value set manually)",
        )

        CfnOutput(self, "TableName", value=self.table.table_name)
        CfnOutput(self, "BucketName", value=self.bucket.bucket_name)
        CfnOutput(self, "TelegramSecretName", value=TELEGRAM_SECRET_NAME)
