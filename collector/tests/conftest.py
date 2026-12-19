import json
from datetime import datetime
from pathlib import Path

import pytest

SAMPLES = Path(__file__).resolve().parent / "samples"


@pytest.fixture(scope="session")
def samples_dir() -> Path:
    return SAMPLES


@pytest.fixture(scope="session")
def captured_at() -> datetime:
    """When the live samples were fetched: parse them 'as of' this moment."""
    manifest = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    return datetime.fromisoformat(manifest["captured_at"])


@pytest.fixture(scope="session")
def sample():
    def read(name: str) -> str:
        return (SAMPLES / name).read_text(encoding="utf-8")

    return read
