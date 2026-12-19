"""Deployment-wide settings. Standard library only: infra/ imports this module too.

REGION is where everything lives: the DynamoDB table, the S3 bucket, Bedrock models, the
AgentCore runtime and browser, SSM and Secrets Manager. Every boto3 client, BedrockModel and
browser session passes ``region_name=config.REGION`` explicitly, so a developer profile whose
default region is elsewhere (e.g. ap-south-1) can't silently redirect calls. Read it as
``config.REGION`` at call time (not ``from shared.config import REGION``) so tests can reload it.
"""

import os

REGION_ENV = "PPB_REGION"
REGION = os.environ.get(REGION_ENV, "us-east-1")

# Names shared by infra/ (which creates them) and the code that reads them.
TELEGRAM_TOKEN_SECRET = "ppb/telegram-bot-token"
TELEGRAM_WEBHOOK_SECRET = "ppb/telegram-webhook-secret"  # setWebhook secret_token
AGENT_ARN_PARAM = "/ppb/agent-runtime-arn"  # AgentStack writes it, the collector reads it

# Default Bedrock inference profiles (env EXTRACT_MODEL_ID / PLAN_MODEL_ID override them).
EXTRACT_MODEL_ID_DEFAULT = "us.amazon.nova-2-lite-v1:0"
PLAN_MODEL_ID_DEFAULT = "us.amazon.nova-pro-v1:0"
