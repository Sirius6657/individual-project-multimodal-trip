"""Select the three headline options and generate their inspectable reasons."""

from __future__ import annotations

from typing import Iterable, Sequence

from .formatting import format_duration, is_rail_high_speed, is_rail_transfer
from .generator import required_transfer_minutes, transfer_wait_minutes
from .metrics import compare_to_baseline, generalized_cost_cny, time_value_analysis
from .models import Scheme


def _complete(scheme: Scheme) -> bool:
    return (
        scheme.total_price_cny is not None
        and scheme.total_duration_min is not None
    )


def transfer_cities(scheme: Scheme) -> list[str]:
    """Cities where one leg ends and the next leg starts."""
    return [leg.destination for leg in scheme.legs[:-1]]


def mode_family(scheme: Scheme) -> str:
    """Short human-readable family label for a scheme."""
    modes = {leg.mode for leg in scheme.legs}
    if len(scheme.legs) == 1:
        leg = scheme.legs[0]
        if modes == {"flight"}:
            return "直飞"
        if is_rail_transfer(leg):
            return "铁路中转（含高铁）" if is_rail_high_speed(leg) else "铁路中转"
        return "高铁/动车直达" if is_rail_high_speed(leg) else "火车直达"
    if "flight" in modes and "train" in modes:
        return "空铁联运（含高铁）" if any(is_rail_high_speed(leg) for leg in scheme.legs) else "空铁联运"
    if modes == {"flight"}:
        return "双飞中转"
    if modes == {"train"}:
        return "火车中转（含高铁）" if any(is_rail_high_speed(leg) for leg in scheme.legs) else "火车中转"
    return "混合中转"


def select_primary_schemes(
    schemes: Iterable[Scheme],
    tourist_cities: Iterable[str] = (),
    limit: int = 3,
    time_value_cny_per_hour: float = 30.0,
) -> list[tuple[str, Scheme]]:
    """Pick up to three distinct headline schemes by different angles.

    The first is the fastest option; the second is the lowest
    ``price + time_value * duration`` among the remaining schemes (so the
    three cards stay distinct); the third prefers a transfer via a configured
    tourist city.  If a role is unavailable, a neutral remaining candidate
    fills the slot.
    """
    eligible = sorted(
        (scheme for scheme in schemes if _complete(scheme)),
        key=lambda scheme: str(scheme.scheme_id),
    )
    if not eligible:
        return []
    tourist = {city for city in tourist_cities if city}
    selected: list[tuple[str, Scheme]] = []
    used: set[str] = set()

    def take(role: str, pool: Sequence[Scheme], key) -> bool:
        candidates = [scheme for scheme in pool if scheme.scheme_id not in used]
        if not candidates:
            return False
        chosen = min(candidates, key=key)
        selected.append((role, chosen))
        used.add(chosen.scheme_id)
        return True

    fastest = min(
        eligible,
        key=lambda scheme: (
            scheme.total_duration_min,
            scheme.total_price_cny,
            scheme.scheme_id,
        ),
    )
    take(
        "省时首选",
        eligible,
        lambda scheme: (
            scheme.total_duration_min,
            scheme.total_price_cny,
            scheme.scheme_id,
        ),
    )

    cheapest_key = lambda scheme: (
        scheme.total_price_cny,
        scheme.total_duration_min,
        scheme.scheme_id,
    )
    def generalized_key(scheme: Scheme) -> tuple[float, float, float, str]:
        cost = generalized_cost_cny(scheme, time_value_cny_per_hour)
        return (
            cost if cost is not None else float("inf"),
            scheme.total_price_cny if scheme.total_price_cny is not None else float("inf"),
            scheme.total_duration_min if scheme.total_duration_min is not None else float("inf"),
            scheme.scheme_id,
        )

    if not take("综合值首选", eligible, generalized_key):
        take("综合值首选", eligible, cheapest_key)

    tourist_links = [
        scheme
        for scheme in eligible
        if len(scheme.legs) > 1
        and any(city in tourist for city in transfer_cities(scheme))
    ]
    take(
        "路过旅游城市",
        tourist_links,
        lambda scheme: (
            scheme.total_price_cny,
            scheme.total_duration_min,
            scheme.scheme_id,
        ),
    )

    neutral_key = lambda scheme: (
        scheme.total_price_cny,
        scheme.total_duration_min,
        scheme.scheme_id,
    )
    for role in ("均衡备选", "其他备选"):
        if len(selected) >= limit:
            break
        take(role, eligible, neutral_key)

    return selected[:limit]


def transfer_text(scheme: Scheme) -> list[str]:
    """Human-readable transfer wait and required-buffer statements."""
    statements: list[str] = []
    for previous, following in zip(scheme.legs, scheme.legs[1:]):
        wait = transfer_wait_minutes(previous, following)
        required = required_transfer_minutes(previous, following)
        if wait is None:
            wait_text = "等待时间未知"
        else:
            wait_text = f"等待 {format_duration(wait)}"
        statements.append(
            f"{previous.destination}：{wait_text}（当前规则最小缓冲 {format_duration(required)}）"
        )
    return statements


def recommendation_reasons(
    scheme: Scheme,
    baseline: Scheme,
    role: str,
    *,
    budget: float | None = None,
    tourist_cities: Iterable[str] = (),
    time_value_cny_per_hour: float = 30.0,
) -> list[str]:
    """Return short reasons that point to concrete facts, not hidden scores."""
    reasons: list[str] = []
    price = scheme.total_price_cny
    duration = scheme.total_duration_min
    if price is None or duration is None:
        return ["缺少完整价格或时长，不能作为可靠推荐。"]

    duration_text = format_duration(duration)
    if role == "省时首选":
        reasons.append(f"省时间：总耗时约 {duration_text}，是当前可行方案中最短的。")
    elif role in ("综合值首选", "性价比首选"):
        cost = generalized_cost_cny(scheme, time_value_cny_per_hour)
        if cost is None:
            reasons.append("缺失价格或时长，无法计算综合成本。")
        else:
            reasons.append(
                f"综合值：在省时首选之外，按时间价值 ¥{time_value_cny_per_hour:.0f}/小时，"
                f"综合成本 ¥{cost:.0f}（总价 + 时间价值 × 总耗时）最低。"
            )
    elif role == "路过旅游城市":
        tourist = set(tourist_cities)
        passed = [city for city in transfer_cities(scheme) if city in tourist]
        if passed:
            reasons.append(
                "路过旅游城市：" + "、".join(passed) + "可作为中途停留/游览点，"
                "适合愿意牺牲一点时间换体验的出行。"
            )
        else:
            reasons.append("中转路线，可把中转城市作为顺路停留的备选点。")
    else:
        reasons.append(
            f"综合备选：总价 ¥{price:.0f}、总耗时约 {duration_text}，适合作为其他条件下的替代。"
        )

    comparison = compare_to_baseline(scheme, baseline)
    saving = comparison.get("saving_cny")
    extra = comparison.get("extra_time_min")
    if saving is not None and extra is not None:
        if saving > 0 and extra > 0:
            reasons.append(
                f"比最低价直飞省 ¥{saving:.0f}，多花约 {format_duration(extra)}。"
            )
        elif saving > 0 and extra <= 0:
            reasons.append(
                f"比最低价直飞省 ¥{saving:.0f}，且不增加旅行时间。"
            )
        elif saving <= 0:
            reasons.append(
                f"比最低价直飞贵 ¥{abs(saving):.0f}，额外耗时约 {format_duration(extra)}；"
                "主要价值在时刻或中转体验。"
            )
        elif extra > 0:
            reasons.append(f"比最低价直飞多花约 {format_duration(extra)}，省钱不明显。")

    if scheme.scheme_id != baseline.scheme_id and saving is not None and extra is not None:
        analysis = time_value_analysis(scheme, baseline, time_value_cny_per_hour)
        net = analysis.get("net_saving_cny")
        if net is not None:
            verdict = analysis.get("verdict")
            if verdict == "no_extra_time":
                reasons.append(
                    f"按你的时间价值 ¥{time_value_cny_per_hour:.0f}/小时："
                    f"不增加旅行时间且省 ¥{saving:.0f}，综合更优。"
                )
            else:
                verdict_text = {
                    "worth": "值得",
                    "even": "持平",
                    "not_worth": "不值得",
                }.get(str(verdict), "无法判断")
                net_text = f"{'+' if net >= 0 else '-'}¥{abs(net):.0f}"
                break_even = analysis.get("break_even_time_value_cny_per_hour")
                break_text = ""
                if isinstance(break_even, (int, float)) and break_even > 0:
                    break_text = f"，临界时间价值 ¥{break_even:.0f}/小时"
                reasons.append(
                    f"按你的时间价值 ¥{time_value_cny_per_hour:.0f}/小时："
                    f"时间成本 ¥{analysis.get('time_cost_cny', 0):.0f}，"
                    f"净节省 {net_text}{break_text}（{verdict_text}）。"
                )

    if len(scheme.legs) > 1:
        for statement in transfer_text(scheme):
            reasons.append("换乘 " + statement + "。")
    else:
        reasons.append("直达方案，无需换乘。")

    if budget is not None:
        if price <= float(budget):
            reasons.append(f"总价在心理价位 ¥{budget:.0f} 内。")
        else:
            reasons.append(f"总价高于心理价位 ¥{price - float(budget):.0f}。")
    return reasons
