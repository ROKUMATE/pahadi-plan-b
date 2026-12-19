"""Every AWS client factory must pin shared.config.REGION, whatever the developer's profile says.

The fixture recreates the real trap: a profile/default region of ap-south-1. Each factory below
must still resolve us-east-1. Creating clients needs no network; dummy keys skip the credential
chain (and its instance-metadata probes).
"""

import importlib

import boto3
import pytest

from shared import config

MUMBAI = "ap-south-1"


@pytest.fixture
def mumbai_profile(tmp_path, monkeypatch):
    aws_config = tmp_path / "config"
    aws_config.write_text(f"[default]\nregion = {MUMBAI}\n")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(aws_config))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "credentials"))
    monkeypatch.setenv("AWS_DEFAULT_REGION", MUMBAI)
    monkeypatch.setenv("AWS_REGION", MUMBAI)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    for var in ("AWS_PROFILE", "AWS_SESSION_TOKEN", config.REGION_ENV):
        monkeypatch.delenv(var, raising=False)
    original = config.REGION
    importlib.reload(config)  # re-read PPB_REGION (unset here) -> the default
    assert boto3.session.Session().region_name == MUMBAI  # the trap is armed
    yield
    config.REGION = original


def test_default_region_is_us_east_1(mumbai_profile):
    assert config.REGION == "us-east-1"


def test_dynamo_store_from_env(mumbai_profile, monkeypatch):
    from shared.store import DynamoStore

    monkeypatch.setenv("PPB_TABLE", "ppb-table")
    monkeypatch.setenv("PPB_BUCKET", "ppb-bucket")
    store = DynamoStore.from_env()
    assert store.table.meta.client.meta.region_name == "us-east-1"
    assert store.s3.meta.region_name == "us-east-1"


def test_collector_agentcore_invoker(mumbai_profile):
    from collector.handler import AgentCoreInvoker

    invoker = AgentCoreInvoker()
    assert invoker.client.meta.region_name == "us-east-1"
    assert invoker.ssm.meta.region_name == "us-east-1"


def test_ppb_region_overrides(mumbai_profile, monkeypatch):
    monkeypatch.setenv(config.REGION_ENV, "us-west-2")
    importlib.reload(config)
    from collector.handler import AgentCoreInvoker

    assert AgentCoreInvoker().ssm.meta.region_name == "us-west-2"
