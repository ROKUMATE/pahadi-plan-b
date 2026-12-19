"""Open-Meteo forecast adapter (free, no API key).

One request covers every corridor checkpoint; the response is a list in request order (the
returned coordinates are snapped to the model grid, so we match by position). Hourly
``snowfall`` (cm) is the amount in the PRECEDING hour, so the next-12h window is the slots with
``now < time <= now + 12h``. Each segment takes its worst checkpoint.
"""

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

from collector.feeds import http_get
from shared.corridor import SEGMENTS
from shared.schemas import WeatherSnapshot

logger = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"


class _Outlook(NamedTuple):
    snow_12h: float
    snow_24h: float
    min_temp_12h: float
    min_vis_12h: float | None


def checkpoints() -> list[tuple[float, float]]:
    """Unique segment points in corridor order: the request's location list."""
    seen: dict[tuple[float, float], None] = {}
    for seg in SEGMENTS:
        for point in seg["points"]:
            seen.setdefault(point, None)
    return list(seen)


def fetch() -> str:
    """ONE request for every checkpoint (Open-Meteo takes comma-separated coordinates)."""
    points = checkpoints()
    return http_get(
        URL,
        {
            "latitude": ",".join(f"{lat:.2f}" for lat, _ in points),
            "longitude": ",".join(f"{lon:.2f}" for _, lon in points),
            "hourly": "snowfall,temperature_2m,visibility",
            "timezone": "Asia/Kolkata",
            "forecast_days": 2,
        },
    )


def _outlook(location: dict, now: datetime) -> _Outlook | None:
    tz = timezone(timedelta(seconds=location.get("utc_offset_seconds", 0)))
    hourly = location["hourly"]
    times = [datetime.fromisoformat(t).replace(tzinfo=tz) for t in hourly["time"]]
    nulls = [None] * len(times)
    snow, temp = hourly.get("snowfall", nulls), hourly.get("temperature_2m", nulls)
    vis = hourly.get("visibility", nulls)

    in_12h = [i for i, t in enumerate(times) if now < t <= now + timedelta(hours=12)]
    in_24h = [i for i, t in enumerate(times) if now < t <= now + timedelta(hours=24)]
    temps = [temp[i] for i in in_12h if temp[i] is not None]
    if not in_12h or not temps:
        return None
    visibilities = [vis[i] for i in in_12h if vis[i] is not None]
    return _Outlook(
        snow_12h=sum(snow[i] or 0.0 for i in in_12h),
        snow_24h=sum(snow[i] or 0.0 for i in in_24h),
        min_temp_12h=min(temps),
        min_vis_12h=min(visibilities) if visibilities else None,
    )


def parse(raw: str, now: datetime) -> list[WeatherSnapshot]:
    """One WeatherSnapshot per segment (worst checkpoint); segments without data are skipped."""
    data = json.loads(raw)
    locations = data if isinstance(data, list) else [data]
    points = checkpoints()
    if len(locations) != len(points):
        raise ValueError(f"expected {len(points)} locations, got {len(locations)}")
    by_point = {point: _outlook(loc, now) for point, loc in zip(points, locations, strict=True)}

    snapshots = []
    for seg in SEGMENTS:
        outlooks = [o for p in seg["points"] if (o := by_point[p]) is not None]
        if not outlooks:
            logger.warning("openmeteo: no forecast hours for %s at %s", seg["id"], now)
            continue
        visibilities = [o.min_vis_12h for o in outlooks if o.min_vis_12h is not None]
        snapshots.append(
            WeatherSnapshot(
                segment_id=seg["id"],
                fetched_at=now,
                snowfall_cm_next_12h=round(max(o.snow_12h for o in outlooks), 1),
                snowfall_cm_next_24h=round(max(o.snow_24h for o in outlooks), 1),
                min_temp_c_next_12h=round(min(o.min_temp_12h for o in outlooks), 1),
                min_visibility_m_next_12h=min(visibilities) if visibilities else None,
            )
        )
    return snapshots


def entry_count(raw: str) -> int:
    """Locations in the response (one per checkpoint)."""
    data = json.loads(raw)
    return len(data) if isinstance(data, list) else 1
