import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from agent.app import invoke

FIXTURES = Path(__file__).resolve().parents[2] / "shared" / "fixtures"


def test_entrypoint_accepts_fixture_payload():
    payload = json.loads((FIXTURES / "new_items.json").read_text(encoding="utf-8"))
    assert isinstance(invoke(payload), dict)


def test_entrypoint_rejects_bad_payload():
    with pytest.raises(ValidationError):
        invoke({"new_items": []})  # missing trip_id
