"""Helpers for the deploy scripts: repo imports, stack outputs, secrets. Region is pinned to
shared.config.REGION like everything else; AWS credentials come from the usual chain
(e.g. AWS_PROFILE)."""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared import config  # noqa: E402


def client(service: str):
    import boto3

    return boto3.client(service, region_name=config.REGION)


def stack_outputs(stack: str, cfn=None) -> dict[str, str]:
    cfn = cfn or client("cloudformation")
    (found,) = cfn.describe_stacks(StackName=stack)["Stacks"]
    return {o["OutputKey"]: o["OutputValue"] for o in found.get("Outputs", [])}


def secret(name: str, secrets=None) -> str:
    secrets = secrets or client("secretsmanager")
    return secrets.get_secret_value(SecretId=name)["SecretString"].strip()
