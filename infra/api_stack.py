"""HTTP API + Telegram webhook + SES sending (owner: @B)."""

from aws_cdk import Stack
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_s3 as s3
from constructs import Construct


class ApiStack(Stack):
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
        #  - lambda_.Function, Python 3.12, arm64, handler "api.handler.handler"; asset bundled
        #    like the collector (shared/ + api/ + api/requirements.txt).
        #  - apigatewayv2.HttpApi with CORS for the web app; routes as in docs/api.md.
        #  - Grants: table read/write, secretsmanager:GetSecretValue on
        #    core_stack.TELEGRAM_SECRET_NAME, ses:SendEmail; PPB_AGENT_ARN env if needed.
        #  - CfnOutput the API URL (@C's VITE_API_URL) and the Telegram webhook URL.
