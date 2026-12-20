"""HTTP API + Lambda: trips, timeline, replay trigger, Telegram webhook, SES sending."""

import os

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_apigatewayv2 as apigwv2
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from constructs import Construct

from agent_stack import foundation_model
from bundling import python_code
from shared import config
from shared.keys import BUCKET_ENV, TABLE_NAME_ENV

ROUTES = [
    ("/trips", apigwv2.HttpMethod.POST),
    ("/trips/parse", apigwv2.HttpMethod.POST),
    ("/email-status", apigwv2.HttpMethod.GET),
    ("/trips/{trip_id}", apigwv2.HttpMethod.GET),
    ("/trips/{trip_id}/timeline", apigwv2.HttpMethod.GET),
    ("/replay", apigwv2.HttpMethod.POST),
    ("/telegram/webhook", apigwv2.HttpMethod.POST),
]
# The routes are unauthenticated (hackathon scope) and /replay spends Bedrock tokens: keep the
# blast radius small.
THROTTLE_RATE, THROTTLE_BURST = 5, 10


def setting(stack: Stack, context_key: str, env_key: str) -> str:
    """-c senderEmail=... on the CLI, else the env var, else empty."""
    return str(stack.node.try_get_context(context_key) or os.environ.get(env_key, "")).strip()


LOCAL_ORIGIN = "http://localhost:5173"  # the Vite dev server


def cors_origins(web_origin: str) -> list[str]:
    """``-c webOrigin=https://main.xxx.amplifyapp.com`` (comma-separated for several) allows that
    site and the local dev server; unset allows any origin (the API is unauthenticated anyway)."""
    origins = [o.strip().rstrip("/") for o in web_origin.split(",") if o.strip()]
    return [*origins, LOCAL_ORIGIN] if origins else ["*"]


class ApiStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        table: dynamodb.ITable,
        bucket: s3.IBucket,
        collector_function: lambda_.IFunction,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)
        region, account = self.region, self.account
        self.table, self.bucket = table, bucket

        function = lambda_.Function(
            self,
            "Function",
            description="Pahadi Plan B HTTP API and Telegram webhook",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="api.handler.handler",
            code=python_code(["shared", "api"], "api/requirements.txt"),
            timeout=Duration.seconds(20),
            memory_size=256,
            environment={
                TABLE_NAME_ENV: table.table_name,
                BUCKET_ENV: bucket.bucket_name,
                config.REGION_ENV: config.REGION,
                "SENDER_EMAIL": setting(self, "senderEmail", "SENDER_EMAIL"),
                "DEMO_HOTEL_EMAIL": setting(self, "hotelEmail", "DEMO_HOTEL_EMAIL"),
                "COLLECTOR_FUNCTION": collector_function.function_name,
                "EXTRACT_MODEL_ID": config.EXTRACT_MODEL_ID_DEFAULT,
            },
            log_group=logs.LogGroup(
                self,
                "Logs",
                retention=logs.RetentionDays.TWO_WEEKS,
                removal_policy=RemovalPolicy.DESTROY,
            ),
        )
        table.grant_read_write_data(function)
        collector_function.grant_invoke(function)
        function.add_to_role_policy(
            iam.PolicyStatement(
                sid="ReadTelegramSecrets",
                actions=["secretsmanager:GetSecretValue"],
                resources=[
                    f"arn:aws:secretsmanager:{region}:{account}:secret:{name}-*"
                    for name in (config.TELEGRAM_TOKEN_SECRET, config.TELEGRAM_WEBHOOK_SECRET)
                ],
            )
        )
        function.add_to_role_policy(
            iam.PolicyStatement(
                sid="SendHotelEmail",
                actions=["ses:SendEmail"],  # sesv2 SendEmail
                resources=[f"arn:aws:ses:{region}:{account}:identity/*"],
            )
        )
        function.add_to_role_policy(
            iam.PolicyStatement(
                sid="CheckHotelEmailIdentity",  # read-only: GET /email-status, never creates one
                actions=["ses:GetEmailIdentity"],
                resources=[f"arn:aws:ses:{region}:{account}:identity/*"],
            )
        )

        model = config.EXTRACT_MODEL_ID_DEFAULT
        function.add_to_role_policy(
            iam.PolicyStatement(
                sid="ParseItinerary",
                actions=["bedrock:InvokeModel"],  # Converse needs InvokeModel
                resources=[
                    f"arn:aws:bedrock:{region}:{account}:inference-profile/{model}",
                    # a US profile routes to the model in any US region
                    f"arn:aws:bedrock:*::foundation-model/{foundation_model(model)}",
                ],
            )
        )

        api = apigwv2.HttpApi(
            self,
            "HttpApi",
            description="Pahadi Plan B API",
            cors_preflight=apigwv2.CorsPreflightOptions(
                allow_origins=cors_origins(setting(self, "webOrigin", "WEB_ORIGIN")),
                allow_methods=[
                    apigwv2.CorsHttpMethod.GET,
                    apigwv2.CorsHttpMethod.POST,
                    apigwv2.CorsHttpMethod.OPTIONS,
                ],
                allow_headers=["content-type"],
                max_age=Duration.hours(1),
            ),
        )
        integration = integrations.HttpLambdaIntegration("Lambda", function)
        for path, method in ROUTES:
            api.add_routes(path=path, methods=[method], integration=integration)
        stage = api.default_stage.node.default_child  # CfnStage
        stage.default_route_settings = apigwv2.CfnStage.RouteSettingsProperty(
            throttling_rate_limit=THROTTLE_RATE, throttling_burst_limit=THROTTLE_BURST
        )

        self.api = api
        CfnOutput(self, "ApiUrl", value=api.api_endpoint)
        CfnOutput(self, "WebhookUrl", value=f"{api.api_endpoint}/telegram/webhook")
        CfnOutput(self, "FunctionName", value=function.function_name)
