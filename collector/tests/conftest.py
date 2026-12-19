import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from collector.feeds import openmeteo
from shared.corridor import IST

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


@pytest.fixture(scope="session")
def forecast():
    """Build Open-Meteo-shaped JSON for every checkpoint: 48 IST hours from today 00:00.

    ``heavy_point`` gets 1 cm snow every hour, -6 °C and 150 m visibility; every other
    checkpoint is dry, +4 °C, with no visibility data.
    """

    def build(now: datetime, heavy_point: tuple[float, float] | None = None) -> str:
        start = now.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
        times = [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(48)]
        locations = []
        for point in openmeteo.checkpoints():
            heavy = point == heavy_point
            locations.append(
                {
                    "latitude": point[0],
                    "longitude": point[1],
                    "utc_offset_seconds": 19800,
                    "hourly": {
                        "time": times,
                        "snowfall": [1.0 if heavy else 0.0] * 48,
                        "temperature_2m": [-6.0 if heavy else 4.0] * 48,
                        "visibility": [150.0 if heavy else None] * 48,
                    },
                }
            )
        return json.dumps(locations)

    return build
