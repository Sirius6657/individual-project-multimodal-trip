"""Rule-based explanations using already-computed numbers only."""

from __future__ import annotations

from .models import Scheme


def explain_scheme(
    scheme: Scheme,
    baseline: Scheme,
    comparison: dict,
    time_value_cny_per_hour: float,
) -> str:
    """Return a short, inspectable explanation; no LLM or hidden ranking."""
    price = scheme.total_price_cny
    if price is None:
        return "该方案存在缺失价格，不能作为可靠推荐。"

    baseline_price = baseline.total_price_cny
    if baseline_price is None:
        return "当前没有可用的直飞价格基线。"

    duration_hours = (scheme.total_duration_min or 0) / 60
    saving = comparison.get("saving_cny")
    extra_time = comparison.get("extra_time_min")
    saved_per_hour = comparison.get("saved_per_hour")

    if scheme.scheme_id == baseline.scheme_id:
        return (
            f"这是最低价直飞基线：总价 {price:.0f} 元，"
            f"总耗时约 {duration_hours:.1f} 小时。"
        )

    if saving is not None and extra_time is not None:
        if extra_time > 0 and saving > 0:
            rate_text = (
                f"折合每多花 1 小时节省 {saved_per_hour:.1f} 元"
                if saved_per_hour is not None and saved_per_hour != float("inf")
                else "节省金额需结合具体时间价值判断"
            )
            compared = "高于" if (saved_per_hour or 0) >= time_value_cny_per_hour else "低于"
            return (
                f"该方案总价 {price:.0f} 元、总耗时约 {duration_hours:.1f} 小时；"
                f"相对直飞省 {saving:.0f} 元，多花 {extra_time / 60:.1f} 小时，"
                f"{rate_text}，{compared}你设定的时间价值 {time_value_cny_per_hour:.0f} 元/小时。"
            )
        if saving > 0 and extra_time <= 0:
            return (
                f"该方案总价 {price:.0f} 元，比直飞省 {saving:.0f} 元，"
                f"且不增加旅行时间（额外耗时 {extra_time / 60:.1f} 小时）。"
            )
        if saving <= 0:
            return (
                f"该方案总价 {price:.0f} 元，比直飞基线贵 {abs(saving):.0f} 元，"
                f"额外耗时 {extra_time / 60:.1f} 小时；它主要提供时刻或换乘上的替代选择。"
            )
    return f"该方案总价 {price:.0f} 元、总耗时约 {duration_hours:.1f} 小时。"
