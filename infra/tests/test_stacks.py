"""CDK assertion tests: every stack synthesizes (bundling and Docker skipped) with its key
resources, all in the project region whatever the CLI's default region is."""

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Match, Template

from app import build
from shared import config


def synth(monkeypatch, tmp_path, **context) -> dict[str, Template]:
    monkeypatch.setenv("CDK_DEFAULT_ACCOUNT", "111111111111")
    monkeypatch.setenv("CDK_DEFAULT_REGION", "ap-south-1")  # a profile elsewhere must not matter
    app = cdk.App(
        outdir=str(tmp_path),
        context={"aws:cdk:bundling-stacks": [], **context},  # no uv/Docker in unit tests
    )
    stacks = build(app)
    for stack in stacks.values():
        assert stack.region == "us-east-1"
    return {name: Template.from_stack(stack) for name, stack in stacks.items()}


@pytest.fixture
def templates(monkeypatch, tmp_path) -> dict[str, Template]:
    return synth(monkeypatch, tmp_path, senderEmail="sender@example.org")


def policy_actions(template: Template) -> set[str]:
    actions: set[str] = set()
    for policy in template.find_resources("AWS::IAM::Policy").values():
        for statement in policy["Properties"]["PolicyDocument"]["Statement"]:
            got = statement["Action"]
            actions.update([got] if isinstance(got, str) else got)
    return actions


def test_core(templates):
    core = templates["core"]
    core.has_resource_properties(
        "AWS::DynamoDB::Table",
        {
            "BillingMode": "PAY_PER_REQUEST",
            "TimeToLiveSpecification": {"AttributeName": "ttl", "Enabled": True},
        },
    )
    core.resource_count_is("AWS::SecretsManager::Secret", 2)
    core.has_resource_properties(
        "AWS::SecretsManager::Secret",
        {
            "Name": config.TELEGRAM_WEBHOOK_SECRET,
            "GenerateSecretString": Match.object_like({"ExcludePunctuation": True}),
        },
    )
    core.has_resource_properties(
        "AWS::SecretsManager::Secret", {"Name": config.TELEGRAM_TOKEN_SECRET}
    )


def test_agent_runtime(templates):
    agent = templates["agent"]
    agent.has_resource_properties(
        "AWS::BedrockAgentCore::Runtime",
        {
            "AgentRuntimeName": "ppb_agent",
            "NetworkConfiguration": {"NetworkMode": "PUBLIC"},
            "ProtocolConfiguration": "HTTP",
            "EnvironmentVariables": Match.object_like(
                {
                    "PPB_REGION": "us-east-1",
                    "EXTRACT_MODEL_ID": config.EXTRACT_MODEL_ID_DEFAULT,
                    "PLAN_MODEL_ID": config.PLAN_MODEL_ID_DEFAULT,
                    "USE_BROWSER": "false",
                    "PPB_TABLE": Match.any_value(),
                    "PPB_BUCKET": Match.any_value(),
                }
            ),
            "AgentRuntimeArtifact": {"ContainerConfiguration": {"ContainerUri": Match.any_value()}},
        },
    )
    agent.has_resource_properties(
        "AWS::IAM::Role",
        {
            "AssumeRolePolicyDocument": Match.object_like(
                {
                    "Statement": [
                        Match.object_like(
                            {"Principal": {"Service": "bedrock-agentcore.amazonaws.com"}}
                        )
                    ]
                }
            )
        },
    )
    actions = policy_actions(agent)
    assert {
        "bedrock:InvokeModel",
        "bedrock:InvokeModelWithResponseStream",
        "secretsmanager:GetSecretValue",
        "bedrock-agentcore:StartBrowserSession",
        "bedrock-agentcore:ConnectBrowserAutomationStream",
        "logs:PutLogEvents",
        "ecr:BatchGetImage",
        "ecr:GetAuthorizationToken",
        "dynamodb:PutItem",
    } <= actions
    nova = next(
        s
        for p in agent.find_resources("AWS::IAM::Policy").values()
        for s in p["Properties"]["PolicyDocument"]["Statement"]
        if s.get("Sid") == "InvokeNova"
    )
    joined = str(nova["Resource"])
    for model in ("nova-2-lite-v1:0", "nova-pro-v1:0"):
        assert f"inference-profile/us.amazon.{model}" in joined
        assert f"foundation-model/amazon.{model}" in joined
    agent.has_resource_properties("AWS::SSM::Parameter", {"Name": config.AGENT_ARN_PARAM})
    agent.has_output("RuntimeArn", {})


def test_collector(templates):
    collector = templates["collector"]
    collector.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "Handler": "collector.handler.handler",
            "Runtime": "python3.12",
            "Architectures": ["arm64"],
            "Timeout": 180,
            "MemorySize": 512,
            "Environment": {"Variables": Match.object_like({"PPB_REGION": "us-east-1"})},
        },
    )
    collector.has_resource_properties("AWS::Lambda::EventInvokeConfig", {"MaximumRetryAttempts": 0})
    collector.has_resource_properties(
        "AWS::Scheduler::Schedule",
        {"ScheduleExpression": "rate(30 minutes)", "State": "ENABLED"},
    )
    actions = policy_actions(collector)
    assert {"bedrock-agentcore:InvokeAgentRuntime", "ssm:GetParameter", "s3:PutObject"} <= actions


@pytest.mark.parametrize("flag", ["false", False, "0"])
def test_schedule_can_be_paused(monkeypatch, tmp_path, flag):
    templates = synth(monkeypatch, tmp_path, scheduleEnabled=flag)
    templates["collector"].has_resource_properties(
        "AWS::Scheduler::Schedule", {"State": "DISABLED"}
    )


def test_api(templates):
    api = templates["api"]
    api.has_resource_properties(
        "AWS::ApiGatewayV2::Api",
        {
            "ProtocolType": "HTTP",
            "CorsConfiguration": Match.object_like(
                {"AllowOrigins": ["*"], "AllowMethods": Match.array_with(["GET", "POST"])}
            ),
        },
    )
    keys = {
        r["Properties"]["RouteKey"] for r in api.find_resources("AWS::ApiGatewayV2::Route").values()
    }
    assert keys == {
        "POST /trips",
        "POST /trips/parse",
        "GET /email-status",
        "GET /trips/{trip_id}",
        "GET /trips/{trip_id}/timeline",
        "POST /replay",
        "POST /telegram/webhook",
    }
    api.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "Handler": "api.handler.handler",
            "Architectures": ["arm64"],
            "Environment": {
                "Variables": Match.object_like(
                    {
                        "SENDER_EMAIL": "sender@example.org",
                        "COLLECTOR_FUNCTION": Match.any_value(),
                        "EXTRACT_MODEL_ID": config.EXTRACT_MODEL_ID_DEFAULT,
                    }
                )
            },
        },
    )
    assert {
        "ses:SendEmail",
        "ses:GetEmailIdentity",
        "lambda:InvokeFunction",
        "secretsmanager:GetSecretValue",
    } <= (policy_actions(api))
    assert "bedrock:InvokeModel" in policy_actions(api)
    api.has_resource_properties(
        "AWS::IAM::Policy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Sid": "ParseItinerary",
                                "Resource": Match.array_with(
                                    [Match.string_like_regexp("inference-profile/us.amazon.nova-2")]
                                ),
                            }
                        )
                    ]
                )
            }
        },
    )
    api.has_resource_properties(
        "AWS::ApiGatewayV2::Stage",
        {"DefaultRouteSettings": {"ThrottlingRateLimit": 5, "ThrottlingBurstLimit": 10}},
    )
    api.has_output("ApiUrl", {})
    api.has_output("WebhookUrl", {})


def test_api_cors_is_tightened_to_the_web_origin(monkeypatch, tmp_path):
    api = synth(monkeypatch, tmp_path, webOrigin="https://main.abc123.amplifyapp.com/")["api"]
    api.has_resource_properties(
        "AWS::ApiGatewayV2::Api",
        {
            "CorsConfiguration": Match.object_like(
                {"AllowOrigins": ["https://main.abc123.amplifyapp.com", "http://localhost:5173"]}
            )
        },
    )
