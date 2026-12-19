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


def test_agent_bedrock_model(mumbai_profile):
    from agent.pipeline import EXTRACT_MODEL_ID, PLAN_MODEL_ID, bedrock_model

    for model_id in (EXTRACT_MODEL_ID, PLAN_MODEL_ID):
        model = bedrock_model(model_id, max_tokens=10)
        assert model.client.meta.region_name == "us-east-1"


def test_agent_browser_session(mumbai_profile, monkeypatch):
    import contextlib

    import bedrock_agentcore.tools.browser_client as browser_client

    from agent.tools import read_article

    regions = []

    @contextlib.contextmanager
    def fake_session(region, **kwargs):
        regions.append(region)
        raise RuntimeError("no network in tests")
        yield  # pragma: no cover

    monkeypatch.setattr(browser_client, "browser_session", fake_session)
    result = read_article("https://example.com/a")
    assert regions == ["us-east-1"]
    assert "could not be loaded" in str(result)


def test_agent_secrets_manager(mumbai_profile):
    from agent.notify import TelegramNotifier

    assert TelegramNotifier().secrets.meta.region_name == "us-east-1"
