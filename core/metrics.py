"""Baseline comparison metrics; formulas stay deterministic and inspectable."""

from __future__ import annotations

from typing import Optional

from .models import Scheme


def compare_to_baseline(scheme: Scheme, baseline: Scheme) -> dict[str, Optional[float]]:
    """Compare a candidate to a direct-flight baseline.

    ``saving_cny`` is positive when the candidate is cheaper.
    ``extra_time_min`` is positive when the candidate takes longer.
    ``saved_per_hour`` is the saved money per extra hour of travel.
    """
    if scheme.total_price_cny is None or baseline.total_price_cny is None:
        return {"saving_cny": None, "extra_time_min": None, "saved_per_hour": None}
    if scheme.total_duration_min is None or baseline.total_duration_min is None:
        return {"saving_cny": None, "extra_time_min": None, "saved_per_hour": None}

    saving = baseline.total_price_cny - scheme.total_price_cny
    extra_time = scheme.total_duration_min - baseline.total_duration_min
    saved_per_hour = None
    if extra_time > 0:
        saved_per_hour = saving / (extra_time / 60.0)
    elif extra_time <= 0 and saving >= 0:
        saved_per_hour = float("inf") if extra_time < 0 else None
    return {
        "saving_cny": saving,
        "extra_time_min": extra_time,
        "saved_per_hour": saved_per_hour,
    }
