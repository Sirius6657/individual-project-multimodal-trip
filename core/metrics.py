"""Baseline comparison metrics; formulas stay deterministic and inspectable."""

from __future__ import annotations

from typing import Optional

from .models import Scheme


def _empty_analysis() -> dict[str, Optional[float] | str]:
    return {
        "saving_cny": None,
        "extra_time_min": None,
        "time_cost_cny": None,
        "net_saving_cny": None,
        "break_even_time_value_cny_per_hour": None,
        "verdict": "unavailable",
    }


def generalized_cost_cny(
    scheme: Scheme,
    time_value_cny_per_hour: float,
) -> Optional[float]:
    """Price plus the monetary value of total travel time.

    This is the ranking score for the value-oriented primary option. It is
    kept as a separate explicit number so the dashboard can show its inputs
    instead of hiding a composite score inside a recommendation function.
    """
    if scheme.total_price_cny is None or scheme.total_duration_min is None:
        return None
    return (
        float(scheme.total_price_cny)
        + float(time_value_cny_per_hour) * float(scheme.total_duration_min) / 60.0
    )


def time_value_analysis(
    scheme: Scheme,
    baseline: Scheme,
    time_value_cny_per_hour: float,
) -> dict[str, Optional[float] | str]:
    """Compare a scheme with the direct baseline using the stated time value.

    ``net_saving_cny = saving_cny - time_value * extra_hours``. A positive
    value means the money saved outweighs the extra time at this user's time
    value. ``break_even_time_value_cny_per_hour`` is only defined for a
    scheme that is both cheaper and slower than the baseline.
    """
    analysis = _empty_analysis()
    comparison = compare_to_baseline(scheme, baseline)
    saving = comparison.get("saving_cny")
    extra = comparison.get("extra_time_min")
    analysis["saving_cny"] = saving
    analysis["extra_time_min"] = extra
    if saving is None or extra is None:
        return analysis

    value = float(time_value_cny_per_hour)
    extra_hours = float(extra) / 60.0
    time_cost = value * extra_hours
    net_saving = float(saving) - time_cost
    analysis["time_cost_cny"] = time_cost
    analysis["net_saving_cny"] = net_saving
    if extra_hours > 0:
        analysis["break_even_time_value_cny_per_hour"] = float(saving) / extra_hours

    if extra == 0:
        analysis["verdict"] = (
            "no_extra_time"
            if saving > 0
            else "even"
            if saving == 0
            else "not_worth"
        )
    elif extra < 0:
        analysis["verdict"] = (
            "worth" if net_saving > 0 else "even" if net_saving == 0 else "not_worth"
        )
    elif saving <= 0:
        analysis["verdict"] = "not_worth"
    else:
        analysis["verdict"] = (
            "worth" if net_saving > 0 else "even" if net_saving == 0 else "not_worth"
        )
    return analysis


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
