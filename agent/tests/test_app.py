"""The AgentCore entrypoint wires payload -> pipeline -> report (stores/notifier patched)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

import agent.app as app_module
from agent import pipeline
from agent.notify import PrintNotifier
from shared.store import LocalStore

FIXTURES = Path(__file__).resolve().parents[2] / "shared" / "fixtures"


def not_a_report(item, now, use_browser):
    return pipeline.ExtractionResult(is_road_status_report=False, reason="test"), pipeline.Usage(
        "fake"
    )


@pytest.fixture
def local_app(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "_store", lambda: LocalStore(tmp_path))
    monkeypatch.setattr(app_module, "_notifier", PrintNotifier)
    monkeypatch.setattr(pipeline, "extract_item", not_a_report)
    monkeypatch.setenv("USE_BROWSER", "false")


def test_entrypoint_runs_pipeline(local_app):
    payload = json.loads((FIXTURES / "new_items.json").read_text(encoding="utf-8"))
    result = app_module.invoke(payload)
    assert result["trip_id"] == payload["trip_id"]
    assert result["items_in"] == len(payload["new_items"])
    assert result["alerted"] is False and result["errors"] == []
    json.dumps(result)  # JSON-serializable for the AgentCore response


def test_entrypoint_rejects_bad_payload(local_app):
    with pytest.raises(ValidationError):
        app_module.invoke({"new_items": []})  # missing trip_id


def test_use_browser_env(monkeypatch):
    monkeypatch.setenv("USE_BROWSER", "false")
    assert app_module._use_browser() is False
    monkeypatch.delenv("USE_BROWSER")
    assert app_module._use_browser() is True  # cloud default
