"""Select headline options and generate inspectable recommendation reasons."""

from __future__ import annotations

from typing import Iterable, Sequence

from .formatting import (
    format_duration,
    is_rail_high_speed,
    is_rail_transfer,
    leg_mode_label,
)
from .generator import required_transfer_minutes, transfer_wait_minutes
from .metrics import compare_to_baseline, generalized_cost_cny, time_value_analysis
from .models import Scheme


def _complete(scheme: Scheme) -> bool:
    return (
        scheme.total_price_cny is not None
        and scheme.total_duration_min is not None
    )


def _complete_schemes(schemes: Iterable[Scheme]) -> list[Scheme]:
    return [scheme for scheme in schemes if _complete(scheme)]


def _price(scheme: Scheme) -> float:
    price = scheme.total_price_cny
    if price is None:
        raise ValueError(f"scheme {scheme.scheme_id} has no complete price")
    return float(price)


def _duration(scheme: Scheme) -> float:
    duration = scheme.total_duration_min
    if duration is None:
        raise ValueError(f"scheme {scheme.scheme_id} has no complete duration")
    return float(duration)


def _scheme_ref(scheme: Scheme) -> str:
    return f"{scheme.scheme_id}（{mode_family(scheme)}）"


def _generalized_key(
    scheme: Scheme,
    time_value_cny_per_hour: float,
) -> tuple[float, float, float, str]:
    cost = generalized_cost_cny(scheme, time_value_cny_per_hour)
    return (
        cost if cost is not None else float("inf"),
        _price(scheme) if _complete(scheme) else float("inf"),
        _duration(scheme) if _complete(scheme) else float("inf"),
        scheme.scheme_id,
    )


def _fmt_dt(value) -> str:
    return value.strftime("%m-%d %H:%M") if value else "时间未知"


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

    take(
        "省时首选",
        eligible,
        lambda scheme: (
            _duration(scheme),
            _price(scheme),
            scheme.scheme_id,
        ),
    )

    def generalized_key(scheme: Scheme) -> tuple[float, float, float, str]:
        cost = generalized_cost_cny(scheme, time_value_cny_per_hour)
        return (
            cost if cost is not None else float("inf"),
            _price(scheme) if _complete(scheme) else float("inf"),
            _duration(scheme) if _complete(scheme) else float("inf"),
            scheme.scheme_id,
        )

    take("综合值首选", eligible, generalized_key)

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
            _price(scheme),
            _duration(scheme),
            scheme.scheme_id,
        ),
    )

    neutral_key = lambda scheme: (
        _price(scheme),
        _duration(scheme),
        scheme.scheme_id,
    )
    for role in ("均衡备选", "其他备选"):
        if len(selected) >= limit:
            break
        take(role, eligible, neutral_key)

    return selected[:limit]


def transfer_text(scheme: Scheme) -> list[str]:
    """Human-readable transfer wait, buffer and connection-risk statements."""
    statements: list[str] = []
    for previous, following in zip(scheme.legs, scheme.legs[1:]):
        wait = transfer_wait_minutes(previous, following)
        required = required_transfer_minutes(previous, following)
        same_place = previous.destination_code == following.origin_code
        place_text = (
            "同站/同机场换乘"
            if same_place
            else "跨站/跨机场换乘（需自行转场）"
        )
        if wait is None:
            wait_text = "等待时间未知"
            buffer_state = "无法判断是否满足最小缓冲"
        else:
            wait_text = f"等待 {format_duration(wait)}"
            buffer_state = (
                "满足当前规则的最小缓冲"
                if wait >= required
                else "低于当前规则的最小缓冲"
            )
        extras: list[str] = [
            "分段票需自行衔接" if same_place else "非联程、需自行转场"
        ]
        if previous.arrive_time is not None and following.depart_time is not None:
            if following.depart_time.date() > previous.arrive_time.date():
                extras.append("需要隔夜等待")
        statements.append(
            f"{previous.destination}：{place_text}，{wait_text}"
            f"（当前规则最小缓冲 {format_duration(required)}，{buffer_state}）；"
            + "，".join(extras)
        )
    return statements


def _itinerary_text(scheme: Scheme) -> str:
    parts = []
    for leg in scheme.legs:
        parts.append(
            f"{leg_mode_label(leg)} {leg.service_no or '未命名'}"
            f"（{leg.origin} {_fmt_dt(leg.depart_time)} → "
            f"{leg.destination} {_fmt_dt(leg.arrive_time)}）"
        )
    return "行程：" + "；".join(parts) + "。"


def _source_text(scheme: Scheme) -> str:
    sources: list[str] = []
    for leg in scheme.legs:
        if leg.source and leg.source not in sources:
            sources.append(leg.source)
    collected = sorted(
        leg.collected_at for leg in scheme.legs if leg.collected_at is not None
    )
    if collected:
        start = collected[0].strftime("%Y-%m-%d %H:%M")
        end = collected[-1].strftime("%Y-%m-%d %H:%M")
        collected_text = (
            f"采集时间 {start}"
            if start == end
            else f"采集时间 {start} 至 {end}"
        )
    else:
        collected_text = "采集时间未记录"
    source_text = "、".join(sources) if sources else "数据源未记录"
    return (
        f"数据来源与提醒：{source_text}；{collected_text}；"
        "价格为查询时点参考价，不保证库存、退改签或出票，"
        "实际以 12306/航司页面为准。"
    )


def _runner_up_note(
    scheme: Scheme,
    role: str,
    all_schemes: Sequence[Scheme],
    tourist_cities: set[str],
    primary_schemes: Sequence[tuple[str, Scheme]],
    time_value_cny_per_hour: float,
) -> str | None:
    rivals = [
        candidate
        for candidate in all_schemes
        if _complete(candidate) and candidate.scheme_id != scheme.scheme_id
    ]
    if not rivals:
        return None

    if role == "省时首选":
        second = min(
            rivals,
            key=lambda candidate: (
                _duration(candidate),
                _price(candidate),
                candidate.scheme_id,
            ),
        )
        diff = _duration(second) - _duration(scheme)
        if diff < 0:
            return f"当前候选不是更快的方案（{_scheme_ref(second)} 总耗时更短），请检查筛选条件。"
        if diff == 0:
            return (
                f"与第二快方案 {_scheme_ref(second)} 总耗时并列 "
                f"{format_duration(_duration(scheme))}，并列时按总价排序靠前。"
            )
        return (
            f"比第二快方案 {_scheme_ref(second)} 快 "
            f"{format_duration(diff)}。"
        )

    if role in ("综合值首选", "性价比首选"):
        used = {
            candidate.scheme_id
            for r, candidate in primary_schemes
            if r == "省时首选"
        }
        pool = [
            candidate
            for candidate in rivals
            if candidate.scheme_id not in used
        ] or rivals
        second = min(
            pool,
            key=lambda candidate: _generalized_key(candidate, time_value_cny_per_hour),
        )
        cost = generalized_cost_cny(scheme, time_value_cny_per_hour)
        second_cost = generalized_cost_cny(second, time_value_cny_per_hour)
        if cost is None or second_cost is None:
            return None
        diff = second_cost - cost
        if diff < -0.5:
            return f"在省时首选之外，{_scheme_ref(second)} 综合成本更低，请检查筛选条件。"
        if abs(diff) <= 0.5:
            return (
                f"在省时首选之外，与 {_scheme_ref(second)} 综合成本并列约 "
                f"¥{cost:.0f}，按总价和总耗时排序靠前。"
            )
        return (
            f"在省时首选之外，综合成本比第二名 {_scheme_ref(second)} "
            f"低 ¥{diff:.0f}。"
        )

    if role == "路过旅游城市":
        pool = [
            candidate
            for candidate in rivals
            if len(candidate.legs) > 1
            and any(city in tourist_cities for city in transfer_cities(candidate))
        ]
        if not pool:
            return None
        second = min(
            pool,
            key=lambda candidate: (
                _price(candidate),
                _duration(candidate),
                candidate.scheme_id,
            ),
        )
        diff = _price(second) - _price(scheme)
        if diff < -0.5:
            return f"在途经旅游城市的换乘方案中，{_scheme_ref(second)} 总价更低，请检查筛选条件。"
        if abs(diff) <= 0.5:
            return (
                f"在途经旅游城市的换乘方案中，与 {_scheme_ref(second)} "
                f"总价并列 ¥{_price(scheme):.0f}，按总耗时排序靠前。"
            )
        return (
            f"在途经旅游城市的换乘方案中，总价比第二名 {_scheme_ref(second)} "
            f"低 ¥{diff:.0f}。"
        )
    return None


def _secondary_positioning(
    scheme: Scheme,
    primary_schemes: Sequence[tuple[str, Scheme]],
    secondary_pool: Sequence[Scheme],
    tourist_cities: set[str],
    time_value_cny_per_hour: float,
) -> list[str]:
    lines: list[str] = []
    primary: dict[str, Scheme] = {}
    for role, candidate in primary_schemes:
        primary.setdefault(role, candidate)

    if not primary:
        lines.append("次选定位：未进入当前主推方案，作为其他候选项供比较。")
    else:
        blockers: list[str] = []
        fastest = primary.get("省时首选")
        if fastest is not None and _complete(fastest):
            diff = _duration(scheme) - _duration(fastest)
            if diff > 0.5:
                blockers.append(
                    f"总耗时比省时首选 {_scheme_ref(fastest)} 多 {format_duration(diff)}"
                )
            elif diff < -0.5:
                blockers.append(
                    f"总耗时比省时首选 {_scheme_ref(fastest)} 少 {format_duration(-diff)}"
                )
            else:
                blockers.append(
                    f"总耗时与省时首选 {_scheme_ref(fastest)} 相同"
                )

        value_role = primary.get("综合值首选") or primary.get("性价比首选")
        if value_role is not None and _complete(value_role):
            cost = generalized_cost_cny(scheme, time_value_cny_per_hour)
            value_cost = generalized_cost_cny(value_role, time_value_cny_per_hour)
            if cost is not None and value_cost is not None:
                diff = cost - value_cost
                if diff > 0.5:
                    blockers.append(
                        f"综合成本比综合值首选 {_scheme_ref(value_role)} 高 ¥{diff:.0f}"
                    )
                elif diff < -0.5:
                    blockers.append(
                        f"综合成本比综合值首选 {_scheme_ref(value_role)} 低 ¥{abs(diff):.0f}"
                    )
                else:
                    blockers.append(
                        f"综合成本与综合值首选 {_scheme_ref(value_role)} 相同"
                    )

        tourist_role = primary.get("路过旅游城市") or primary.get("旅游城市首选")
        if tourist_role is not None:
            passed = [city for city in transfer_cities(scheme) if city in tourist_cities]
            if passed:
                blockers.append(
                    f"也经过旅游城市 {'、'.join(passed)}，"
                    "但总价/总耗时未成为旅游城市首选"
                )
            else:
                blockers.append("未经过配置目录中的旅游城市中转")

        if blockers:
            lines.append(
                "次选定位：未进入当前主推方案，主要因为" + "；".join(blockers) + "。"
            )
        else:
            lines.append("次选定位：未进入当前主推方案，作为补充候选项展示。")

        advantages: list[str] = []
        if fastest is not None and _complete(fastest):
            price_diff = _price(scheme) - _price(fastest)
            duration_diff = _duration(scheme) - _duration(fastest)
            if price_diff < -0.5:
                advantages.append(f"比省时首选便宜 ¥{abs(price_diff):.0f}")
            if duration_diff < -0.5:
                advantages.append(f"比省时首选快 {format_duration(-duration_diff)}")
        if value_role is not None and _complete(value_role):
            cost = generalized_cost_cny(scheme, time_value_cny_per_hour)
            value_cost = generalized_cost_cny(value_role, time_value_cny_per_hour)
            if cost is not None and value_cost is not None and cost < value_cost - 0.5:
                advantages.append(
                    f"综合成本比综合值首选低 ¥{value_cost - cost:.0f}"
                )
        if advantages:
            lines.append("仍值得关注：" + "，".join(advantages) + "。")
        else:
            lines.append("仍值得关注：作为次选提供不同价格、耗时和换乘方式的比较样本。")

    if secondary_pool:
        pool = _complete_schemes(secondary_pool)
        if pool:
            price_sorted = sorted(
                pool,
                key=lambda candidate: (
                    _price(candidate),
                    _duration(candidate),
                    candidate.scheme_id,
                ),
            )
            price_rank = next(
                (
                    index
                    for index, candidate in enumerate(price_sorted, start=1)
                    if candidate.scheme_id == scheme.scheme_id
                ),
                None,
            )
            cost_sorted = sorted(
                pool,
                key=lambda candidate: _generalized_key(candidate, time_value_cny_per_hour),
            )
            cost_rank = next(
                (
                    index
                    for index, candidate in enumerate(cost_sorted, start=1)
                    if candidate.scheme_id == scheme.scheme_id
                ),
                None,
            )
            if price_rank is not None and cost_rank is not None:
                lines.append(
                    f"在次选中的位置：共 {len(pool)} 条次选中，"
                    f"总价排第 {price_rank} 低、综合成本排第 {cost_rank} 低。"
                )
    return lines


def recommendation_reasons(
    scheme: Scheme,
    baseline: Scheme | None,
    role: str,
    *,
    budget: float | None = None,
    tourist_cities: Iterable[str] = (),
    time_value_cny_per_hour: float = 30.0,
    primary_schemes: Sequence[tuple[str, Scheme]] = (),
    all_schemes: Sequence[Scheme] = (),
    secondary_pool: Sequence[Scheme] = (),
) -> list[str]:
    """Return inspectable reasons covering role, tradeoffs, risk and data."""
    reasons: list[str] = []
    price = scheme.total_price_cny
    duration = scheme.total_duration_min
    if price is None or duration is None:
        return ["缺少完整价格或时长，不能作为可靠推荐。"]

    price_value = float(price)
    tourist = {city for city in tourist_cities if city}
    primary_list = list(primary_schemes)
    all_list = list(all_schemes)
    secondary_list = list(secondary_pool)

    if role == "省时首选":
        reasons.append(
            f"省时间：总耗时约 {format_duration(duration)}，是当前可行方案中最短的。"
        )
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
        passed = [city for city in transfer_cities(scheme) if city in tourist]
        if passed:
            reasons.append(
                "路过旅游城市：" + "、".join(passed) + "可作为中途停留/游览点，"
                "适合愿意牺牲一点时间换体验的出行。"
            )
        else:
            reasons.append("中转路线，可把中转城市作为顺路停留的备选点。")
    elif role == "次选":
        reasons.extend(
            _secondary_positioning(
                scheme,
                primary_list,
                secondary_list,
                tourist,
                time_value_cny_per_hour,
            )
        )
    else:
        reasons.append(
            f"综合备选：总价 ¥{price_value:.0f}、总耗时约 {format_duration(duration)}，"
            "在未进入前面角色的候选中按总价和耗时补位。"
        )

    if role != "次选":
        runner_up = _runner_up_note(
            scheme,
            role,
            all_list,
            tourist,
            primary_list,
            time_value_cny_per_hour,
        )
        if runner_up:
            reasons.append(runner_up)

    reasons.append(_itinerary_text(scheme))

    baseline_ok = baseline is not None and _complete(baseline)
    if not baseline_ok:
        reasons.append(
            "缺少完整的直飞基准（价格或时长缺失），无法计算节省金额、额外耗时和时间价值判断。"
        )
    else:
        assert baseline is not None
        reasons.append(
            f"直飞基准：最低价直飞 {_scheme_ref(baseline)}，总价 ¥{_price(baseline):.0f}、"
            f"总耗时 {format_duration(_duration(baseline))}。"
        )
        comparison = compare_to_baseline(scheme, baseline)
        saving = comparison.get("saving_cny")
        extra = comparison.get("extra_time_min")
        if scheme.scheme_id == baseline.scheme_id:
            reasons.append(
                "当前方案即该直飞基准；相对自身的节省金额与额外耗时均为 0，作为其余方案的比较参照。"
            )
        elif saving is None or extra is None:
            reasons.append("当前方案与直飞基准缺少完整价格或时长，无法比较。")
        else:
            if saving > 0 and extra > 0:
                reasons.append(
                    f"相对直飞：比最低价直飞省 ¥{saving:.0f}，多花 {format_duration(extra)}。"
                )
            elif saving > 0 and extra < 0:
                reasons.append(
                    f"相对直飞：比最低价直飞省 ¥{saving:.0f}，且快 {format_duration(-extra)}。"
                )
            elif saving > 0 and extra == 0:
                reasons.append(
                    f"相对直飞：比最低价直飞省 ¥{saving:.0f}，总耗时相同。"
                )
            elif saving == 0 and extra < 0:
                reasons.append(
                    f"相对直飞：与最低价直飞同价，但快 {format_duration(-extra)}。"
                )
            elif saving == 0 and extra > 0:
                reasons.append(
                    f"相对直飞：与最低价直飞同价，但多花 {format_duration(extra)}。"
                )
            elif saving == 0 and extra == 0:
                reasons.append("相对直飞：与最低价直飞同价且总耗时相同。")
            elif saving < 0 and extra < 0:
                reasons.append(
                    f"相对直飞：比最低价直飞贵 ¥{abs(saving):.0f}，但快 {format_duration(-extra)}。"
                )
            elif saving < 0 and extra == 0:
                reasons.append(
                    f"相对直飞：比最低价直飞贵 ¥{abs(saving):.0f}，总耗时相同。"
                )
            else:
                reasons.append(
                    f"相对直飞：比最低价直飞贵 ¥{abs(saving):.0f}，"
                    f"且多花 {format_duration(abs(extra))}。"
                )

    value = float(time_value_cny_per_hour)
    if not baseline_ok:
        reasons.append("时间价值：缺少直飞基准，无法计算时间成本和净节省。")
    elif baseline is not None and scheme.scheme_id == baseline.scheme_id:
        reasons.append(
            f"时间价值：该方案即直飞基准，额外耗时为 0；按你的时间价值 ¥{value:.0f}/小时，"
            "时间成本为 ¥0，不做相对自身的“值不值”判断。"
        )
    else:
        analysis = time_value_analysis(scheme, baseline, value)
        analysis_saving = analysis.get("saving_cny")
        analysis_extra = analysis.get("extra_time_min")
        if analysis_saving is None or analysis_extra is None:
            reasons.append("时间价值：缺少完整价格或时长，无法计算时间成本与净节省。")
        elif value <= 0:
            if float(analysis_saving) > 0:
                cash_text = f"比直飞省 ¥{float(analysis_saving):.0f}"
            elif float(analysis_saving) < 0:
                cash_text = f"比直飞贵 ¥{abs(float(analysis_saving)):.0f}"
            else:
                cash_text = "与直飞同价"
            reasons.append(
                f"时间价值设为 ¥{value:.0f}/小时：本次只比较现金成本（{cash_text}），"
                "未把额外耗时折算为时间成本；如需判断“值不值”，请设置大于 0 的小时价值。"
            )
        else:
            extra_min = float(analysis_extra)
            time_cost = analysis.get("time_cost_cny")
            net = analysis.get("net_saving_cny")
            if net is None or time_cost is None:
                reasons.append("时间价值：缺少完整价格或时长，无法计算净节省。")
            else:
                verdict_text = {
                    "worth": "值得",
                    "even": "持平",
                    "not_worth": "不值得",
                    "no_extra_time": "不增加时间",
                    "unavailable": "无法判断",
                }.get(str(analysis.get("verdict")), "无法判断")
                net_text = f"{'+' if float(net) >= 0 else '-'}¥{abs(float(net)):.0f}"
                break_even = analysis.get("break_even_time_value_cny_per_hour")
                break_text = ""
                if isinstance(break_even, (int, float)) and float(break_even) > 0:
                    break_text = f"，临界时间价值 ¥{float(break_even):.0f}/小时"
                if extra_min > 0:
                    cost_part = (
                        f"额外耗时 {format_duration(extra_min)} 折合时间成本 ¥{abs(float(time_cost)):.0f}"
                    )
                elif extra_min < 0:
                    cost_part = (
                        f"比直飞快 {format_duration(-extra_min)}，折合时间收益 ¥{abs(float(time_cost)):.0f}"
                    )
                else:
                    cost_part = "与直飞总耗时相同，时间成本 ¥0"
                reasons.append(
                    f"按你的时间价值 ¥{value:.0f}/小时：{cost_part}，"
                    f"净节省 {net_text}{break_text}，结论：{verdict_text}。"
                )

    if len(scheme.legs) > 1:
        for statement in transfer_text(scheme):
            reasons.append("换乘与风险：" + statement + "。")
    else:
        reasons.append("直达方案，无需换乘。")

    if budget is None:
        reasons.append("预算：未设置心理价位/预算，未判断是否在预算内。")
    else:
        budget_value = float(budget)
        if price_value <= budget_value:
            reasons.append(
                f"预算：总价 ¥{price_value:.0f} 在心理价位 ¥{budget_value:.0f} 内，"
                f"剩余 ¥{budget_value - price_value:.0f}。"
            )
        else:
            reasons.append(
                f"预算：总价 ¥{price_value:.0f} 高于心理价位 ¥{budget_value:.0f}，"
                f"超出 ¥{price_value - budget_value:.0f}。"
            )

    reasons.append(_source_text(scheme))
    return reasons
