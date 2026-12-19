"""Deterministic per-segment risk scoring (owner: @A). Signatures only; no logic yet.

Bands come from shared.schemas.band_for (>=0.6 red, >=0.3 amber, else green).
"""

from datetime import datetime

from shared.schemas import RoadSignal, Vehicle


def signal_risk(signal: RoadSignal, *, now: datetime, vehicle: Vehicle) -> float:
    """Risk (0..1) contributed by a single RoadSignal.

        risk = status_weight[status] × source_trust[source_type] × confidence × 0.5 ** (age_h / 6)

    * ``age_h`` = hours from ``signal.reported_at`` (the SOURCE's timestamp, not fetched_at) to
      ``now``, so a report halves in weight every 6 hours. Clamp negative ages to 0.
    * ``status_weight`` depends on ``vehicle``: "restricted_4x4" is near-closed for a 2WD car
      but low for a 4x4. "open" should be ~0. Starting point, to tune: closed 1.0,
      restricted_4x4 0.8 (2wd) / 0.2 (4x4), one_way 0.4, unknown 0.3, open 0.0.
    * ``source_trust`` starting point, to tune: police 1.0, sachet 0.9, imd 0.8, news 0.6.

    TODO(@A): implement; keep weights as module constants so the writeup can quote them.
    """
    raise NotImplementedError


def segment_risk(
    signals: list[RoadSignal],
    *,
    snowfall_cm_next_12h: float,
    min_temp_c: float,
    now: datetime,
    vehicle: Vehicle,
) -> float:
    """Combined risk (0..1) for one segment from its reports and its weather outlook.

    * reports: combine ``signal_risk`` over the segment's recent signals (noisy-OR,
      ``1 - Π(1 - r_i)``, is the suggested default; ``max`` is the conservative fallback).
    * weather: ``min(1, snowfall_cm_next_12h / 20)``, plus a black-ice bump when
      ``min_temp_c < -2`` (e.g. +0.2), clamped to [0, 1].
    * combined: ``1 - (1 - reports) * (1 - 0.6 * weather)``

    TODO(@A): implement and unit-test against shared/fixtures/decision.json bands.
    """
    raise NotImplementedError
