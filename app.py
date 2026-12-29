from __future__ import annotations

import os
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from core.amap import AmapClient, AmapError
from core.charts import price_vs_duration_chart
from core.cities import (
    CITY_NAMES,
    CITY_TYPE,
    DEFAULT_HUBS,
    HUB_CATEGORY,
    HUB_NAMES,
    MAX_HUBS,
    build_online_route,
    default_hubs_for,
    normalize_hubs,
    snapshot_route_config,
)
from core.formatting import (
    format_duration,
    leg_mode_label,
    links_markdown,
    scheme_query_links,
)
from core.generator import (
    build_schemes,
    required_transfer_minutes,
    transfer_wait_minutes,
)
from core.loader import DEFAULT_ROUTE_DIR
from core.metrics import compare_to_baseline, time_value_analysis
from core.models import Scheme
from core.online import (
    FlyAICliProvider,
    FlyAINodeProvider,
    QueryError,
    QueryService,
    QueryUnavailable,
)
from core.recommend import (
    mode_family,
    recommendation_reasons,
    select_primary_schemes,
)

st.set_page_config(
    page_title="MMITR · 多模式城际出行方案推荐系统",
    page_icon="🧭",
    layout="wide",
)

st.title("多模式城际出行方案推荐系统（MMITR）")
st.caption(
    "MMITR（Multi-Modal Intercity Travel Recommendation）· 默认示例：沈阳—成都 · 支持自选始终点与换乘城市 · 按路线包组织 · 支持快照与在线查询"
)


def _get_flyai_secret() -> str | None:
    try:
        value = st.secrets.get("FLYAI_API_KEY")
    except Exception:
        value = None
    value = value or os.environ.get("FLYAI_API_KEY")
    return str(value).strip() if value else None


def _build_provider():
    local_provider = FlyAICliProvider()
    if local_provider.available():
        return local_provider
    return FlyAINodeProvider(api_key=_get_flyai_secret())


def _get_amap_web_key() -> str | None:
    try:
        value = st.secrets.get("AMAP_WEB_KEY")
    except Exception:
        value = None
    value = value or os.environ.get("AMAP_WEB_KEY")
    return str(value).strip() if value else None


@st.cache_data(ttl=86400, show_spinner=False)
def _amap_transfer_cached(
    origin_name: str,
    destination_name: str,
    city: str,
) -> dict | None:
    key = _get_amap_web_key()
    if not key:
        return None
    try:
        return AmapClient(key).transfer_advice(origin_name, destination_name, city)
    except AmapError as exc:
        return {"available": False, "error": str(exc)}


try:
    provider = _build_provider()
    base_service = QueryService(DEFAULT_ROUTE_DIR, provider=provider)
    base_route = base_service.route
    base_hubs = [
        hub.get("city", "")
        for hub in base_route.get("hubs", [])
        if isinstance(hub, dict) and hub.get("city")
    ]
except Exception as exc:  # pragma: no cover - visible only in Streamlit
    st.error(f"路线包加载失败：{exc}")
    st.stop()

route = base_route
travel_dates = base_service.static_dates
online_ready = True

with st.sidebar:
    st.header("我的条件")
    st.subheader("行程范围")
    origin = st.selectbox(
        "出发城市",
        CITY_NAMES,
        index=CITY_NAMES.index("沈阳"),
        format_func=lambda city: f"{city}（{CITY_TYPE.get(city, '')}）",
    )
    destination = st.selectbox(
        "到达城市",
        CITY_NAMES,
        index=CITY_NAMES.index("成都"),
        format_func=lambda city: f"{city}（{CITY_TYPE.get(city, '')}）",
    )
    if origin == destination:
        st.error("出发城市和到达城市不能相同。")
        st.stop()
    st.caption(
        f"始终点候选共 {len(CITY_NAMES)} 个：省会/直辖市 + 非省会重点城市。"
    )
    auto_hubs = default_hubs_for(origin, destination)
    customize_hubs = st.checkbox(
        "手动调整换乘城市",
        value=False,
        help="默认按始终点自动选择换乘城市；需要修改时再勾选。",
    )
    if customize_hubs:
        selected_hubs = st.multiselect(
            "换乘城市（最多 6 个）",
            HUB_NAMES,
            default=auto_hubs,
            key=f"hub_selector:{origin}:{destination}",
            format_func=lambda city: f"{city}（{HUB_CATEGORY.get(city, '换乘城市')}）",
            help="综合交通枢纽或知名旅游城市；与始终点相同的城市会自动忽略。",
        )
        if len(selected_hubs) > MAX_HUBS:
            st.warning(f"最多选择 {MAX_HUBS} 个换乘城市，将使用前 {MAX_HUBS} 个。")
        hubs = normalize_hubs(origin, destination, selected_hubs)
        if hubs != list(selected_hubs):
            st.caption("已自动处理与始终点相同的换乘城市，或超出上限的选择。")
    else:
        hubs = normalize_hubs(origin, destination, auto_hubs)
        hub_text = "、".join(hubs) if hubs else "无（仅直达）"
        st.caption(f"换乘城市（自动）：{hub_text}")
    snapshot_ok = (
        origin == base_route.get("origin", {}).get("city")
        and destination == base_route.get("destination", {}).get("city")
        and set(hubs).issubset(set(base_hubs))
    )
    if snapshot_ok:
        route_config = snapshot_route_config(base_route, hubs)
        static_segments = base_service.static_segments
    else:
        route_config = build_online_route(origin, destination, hubs)
        static_segments = []
    service = QueryService(
        DEFAULT_ROUTE_DIR,
        provider=provider,
        route=route_config,
        static_segments=static_segments,
    )
    route = service.route
    travel_dates = service.static_dates
    route_key = (
        f"{origin}|{destination}|{','.join(hubs)}|"
        f"{route.get('route_id', '')}"
    )

    if not travel_dates:
        st.caption("该始终点/换乘组合没有预置快照，将按日期在线查询。")
    st.sidebar.subheader("日期与在线查询")
    date_mode = st.radio(
        "日期来源",
        ["已有快照", "在线查询任意日期"] if travel_dates else ["在线查询任意日期"],
        index=0,
    )
    refresh_online = False
    if date_mode == "已有快照":
        travel_date = st.selectbox("出发日期", travel_dates)
        active_date = travel_date
    else:
        today = date.today()
        if travel_dates:
            default_date = date.fromisoformat(travel_dates[0])
            if default_date < today:
                default_date = today + timedelta(days=1)
        else:
            default_date = today + timedelta(days=1)
        picked_date = st.date_input(
            "出发日期",
            value=default_date,
            min_value=today,
            key="online_date_picker",
        )
        refresh_online = st.checkbox(
            "忽略缓存，重新在线查询",
            value=False,
            help="不勾选时优先读本地缓存；勾选后强制重新调用 FlyAI。",
        )
        if st.button("查询并生成方案", type="primary", use_container_width=True):
            st.session_state["query_request"] = {
                "route_key": route_key,
                "date": picked_date.isoformat(),
                "refresh": refresh_online,
            }
        request = st.session_state.get("query_request")
        if (
            isinstance(request, dict)
            and request.get("route_key") == route_key
            and request.get("date") == picked_date.isoformat()
        ):
            active_date = str(request["date"])
            refresh_online = bool(request.get("refresh", False))
        else:
            active_date = picked_date.isoformat()
            online_ready = False
        st.caption(
            f"本次在线查询将请求 {len(route.get('query_legs', []))} 个路段；"
            "首次查询可能需要几十秒，之后优先复用缓存。"
        )
    if travel_dates:
        st.caption("已有快照：" + "、".join(travel_dates))
    st.sidebar.subheader("预算与时间价值")
    budget = st.number_input(
        "心理价位 / 预算（元）",
        min_value=0.0,
        value=1200.0,
        step=50.0,
        help="用于判断方案是否落在你可接受的预算内；不是群体心理统计值。",
    )
    time_value = st.number_input(
        "时间价值（元/小时）",
        min_value=0.0,
        value=30.0,
        step=5.0,
        help="你愿意为节省 1 小时总行程额外支付多少钱；用于计算综合成本和“值不值”，不改变票价，也不替代预算。",
    )
    st.caption("时间价值只用于综合推荐和“值不值”判断；预算仍是独立条件。")
    st.sidebar.subheader("换乘设置")
    max_transfers = st.slider(
        "最多换乘次数",
        min_value=0,
        max_value=1,
        value=1,
        help="0=只看直达；1=允许一次换乘。",
    )
    with st.expander("数据版本与说明", expanded=False):
        st.caption("路线：" + str(route.get("title", route.get("route_id", "-"))))
        st.caption("数据版本：" + str(route.get("data_version", "-")))
        st.caption("金额来自已有快照或本次在线查询结果；价格以实际购票时为准。")

if date_mode == "在线查询任意日期" and not online_ready:
    st.info("请选择出发日期后点击左侧“查询并生成方案”，再查看该始终点的在线查询结果。")
    st.stop()

try:
    if date_mode == "在线查询任意日期":
        with st.spinner("正在查询出行数据，请稍候..."):
            outcome = service.get_segments(active_date, refresh=refresh_online)
    else:
        outcome = service.get_segments(active_date, refresh=refresh_online)
except QueryUnavailable as exc:
    st.error(f"无法获取 {active_date} 的数据：{exc}")
    st.caption(
        "在线查询需要本机 FlyAI CLI + run.sh，或云端 Node/npx + "
        "FLYAI_API_KEY（Streamlit Secrets）；请检查对应环境配置。"
    )
    st.stop()
except (QueryError, ValueError) as exc:
    st.error(f"在线查询失败：{exc}")
    st.stop()

travel_date = active_date
segments = outcome.segments
st.markdown(
    f"**当前条件：** {origin} → {destination} ｜ 出发日期：{travel_date} ｜ "
    f"预算 ¥{budget:.0f} ｜ 时间价值 ¥{time_value:.0f}/小时 ｜ "
    f"最多换乘 {max_transfers} 次"
)
st.caption(
    f"路线：{route.get('title', route.get('route_id', '-'))} · "
    f"数据来源：{outcome.source_label}"
)
day_segments = [s for s in segments if s.travel_date == travel_date]
if not day_segments:
    st.warning("该日期查询结果为空，无法生成方案。")
    st.stop()
all_schemes = build_schemes(route, day_segments)
schemes = [s for s in all_schemes if len(s.legs) - 1 <= max_transfers]

if not schemes:
    st.error("当前筛选条件下没有可用方案。")
    st.stop()

direct_flights = [
    scheme
    for scheme in schemes
    if len(scheme.legs) == 1 and scheme.legs[0].mode == "flight"
]
if not direct_flights:
    st.error("当前没有可用的直飞航班，无法建立基线。")
    st.stop()

baseline = min(
    direct_flights,
    key=lambda scheme: (
        scheme.total_price_cny if scheme.total_price_cny is not None else float("inf"),
        scheme.total_duration_min if scheme.total_duration_min is not None else float("inf"),
    ),
)


def mode_label(scheme: Scheme) -> str:
    return " → ".join(leg_mode_label(leg) for leg in scheme.legs)


def scheme_label(scheme: Scheme) -> str:
    services = " + ".join(leg.service_no or "未命名" for leg in scheme.legs)
    return f"{scheme.scheme_id} · {mode_label(scheme)} · {services}"


def place_label(city: str, code: str, name: str, kind: str, term: str = "") -> str:
    """Show city, airport/station name and code; no AMap coordinates yet."""
    city = (city or "").strip()
    code = (code or "").strip()
    name = (name or "").strip()
    if name and name != city:
        base = f"{city} {name}".strip()
    elif city:
        base = city
    elif name:
        base = name
    elif kind == "airport":
        base = "机场未命名"
    elif kind == "station":
        base = "车站未命名"
    else:
        base = "地点未知"
    if code:
        base += f"（{code}）"
    if term:
        base += f" {term}"
    return base


def leg_origin_label(leg) -> str:
    return place_label(leg.origin, leg.origin_code, leg.origin_name, leg.origin_type, leg.origin_term)


def leg_destination_label(leg) -> str:
    return place_label(
        leg.destination,
        leg.destination_code,
        leg.destination_name,
        leg.destination_type,
        leg.destination_term,
    )


def render_amap_transfer_advice(previous_leg, next_leg, required_min: int) -> None:
    """Show a text-only AMap transfer suggestion for cross-place changes."""
    arrival_name = (previous_leg.destination_name or "").strip()
    departure_name = (next_leg.origin_name or "").strip()
    city = previous_leg.destination or next_leg.origin
    if not arrival_name or not departure_name or not city:
        return
    advice = _amap_transfer_cached(arrival_name, departure_name, city)
    if not advice:
        return
    if not advice.get("available"):
        st.caption(f"高德换乘建议暂不可用：{advice.get('error', '未知错误')}")
        return
    if advice.get("same_place"):
        st.caption("高德识别到达站/机场与下一段出发站/机场为同一地点。")
        return
    duration_min = int(advice.get("duration_min") or 0)
    distance = advice.get("distance_km")
    distance_text = f"，约 {float(distance):.1f} 公里" if distance is not None else ""
    suggested = max(required_min, duration_min + 30)
    st.info(
        f"高德换乘建议：{arrival_name} → {departure_name}，"
        f"{advice.get('mode_label', '接驳')}约 {format_duration(duration_min)}{distance_text}；"
        f"按规则最小缓冲 {format_duration(required_min)}，建议至少预留 "
        f"{format_duration(suggested)}。"
    )
    st.caption("高德仅提供地点与市内接驳路线估算；实际请以现场交通、值机和安检要求为准。")


def render_itinerary(scheme: Scheme) -> None:
    """Render segment times, places and transfer buffer details."""
    for index, leg in enumerate(scheme.legs, start=1):
        mode_text = leg_mode_label(leg)
        depart = leg.depart_time.strftime("%m-%d %H:%M") if leg.depart_time else "时间未知"
        arrive = leg.arrive_time.strftime("%m-%d %H:%M") if leg.arrive_time else "时间未知"
        st.markdown(f"**{index}. {mode_text} {leg.service_no or '未命名'}**")
        st.write(f"出发：{leg_origin_label(leg)} · {depart}")
        price_text = f"¥{leg.price_cny:.0f}" if leg.price_cny is not None else "价格未知"
        duration_text = format_duration(leg.duration_min)
        st.write(f"到达：{leg_destination_label(leg)} · {arrive} · {duration_text} · {price_text}")
        if leg.journey_type == "中转" and leg.notes:
            st.caption(leg.notes)
        if index < len(scheme.legs):
            next_leg = scheme.legs[index]
            wait = transfer_wait_minutes(leg, next_leg)
            required = required_transfer_minutes(leg, next_leg)
            wait_text = format_duration(wait) if wait is not None else "时间未知"
            next_depart = (
                next_leg.depart_time.strftime("%m-%d %H:%M")
                if next_leg.depart_time
                else "时间未知"
            )
            if leg.destination_code == next_leg.origin_code:
                st.info(
                    f"转机/换乘：{leg_destination_label(leg)}；到达 {arrive}，"
                    f"下一段 {next_depart} 出发，等待 {wait_text}；"
                    f"规则最小缓冲 {format_duration(required)}。"
                )
            else:
                st.warning(
                    f"转机/换乘涉及不同地点：{leg_destination_label(leg)} → "
                    f"{leg_origin_label(next_leg)}；到达 {arrive}，下一段 {next_depart} 出发，"
                    f"等待 {wait_text}；规则最小缓冲 {format_duration(required)}。"
                )
                render_amap_transfer_advice(leg, next_leg, required)


def render_query_links(scheme: Scheme, *, compact: bool = False) -> None:
    """Render 12306 links for rail legs and source links for flights."""
    links = scheme_query_links(scheme)
    if not links:
        return
    if compact:
        st.markdown("**查询链接：** " + links_markdown(links))
        return
    st.markdown("**查询链接**")
    for _kind, label, url in links:
        if url:
            st.link_button(label, url)
        else:
            st.caption(label)


def key_reasons(reasons: list[str], limit: int = 3) -> list[str]:
    """Pick a scannable subset of the full recommendation reasons."""
    preferred_prefixes = (
        "省时间",
        "综合值",
        "路过旅游城市",
        "相对直飞",
        "时间价值",
        "缺少完整的直飞基准",
        "缺少完整",
        "预算",
        "换乘与风险",
        "直达方案",
    )
    picked: list[str] = []
    for prefix in preferred_prefixes:
        for reason in reasons:
            if reason.startswith(prefix) and reason not in picked:
                picked.append(reason)
                break
        if len(picked) >= limit:
            break
    for reason in reasons:
        if len(picked) >= limit:
            break
        if reason not in picked:
            picked.append(reason)
    return picked[:limit]


def comparison_summary(comparison: dict) -> str:
    """Short, readable comparison against the cheapest direct flight."""
    saving = comparison.get("saving_cny")
    extra_time = comparison.get("extra_time_min")
    if saving is None or extra_time is None:
        return "—"
    if saving == 0 and extra_time == 0:
        return "直飞基准"
    parts = []
    if saving > 0:
        parts.append(f"省 ¥{saving:.0f}")
    elif saving < 0:
        parts.append(f"贵 ¥{-saving:.0f}")
    else:
        parts.append("同价")
    if extra_time > 0:
        parts.append(f"多花 {format_duration(extra_time)}")
    elif extra_time < 0:
        parts.append(f"快 {format_duration(-extra_time)}")
    else:
        parts.append("总耗时相同")
    return " · ".join(parts)


rows: list[dict] = []
for scheme in schemes:
    if scheme.total_price_cny is None or scheme.total_duration_min is None:
        continue
    comparison = compare_to_baseline(scheme, baseline)
    analysis = time_value_analysis(scheme, baseline, float(time_value))
    saving = comparison["saving_cny"]
    extra_time = comparison["extra_time_min"]
    rows.append(
        {
            "scheme_id": scheme.scheme_id,
            "scheme_label": scheme_label(scheme),
            "mode_label": mode_label(scheme),
            "total_price_cny": scheme.total_price_cny,
            "total_duration_h": scheme.total_duration_min / 60.0,
            "saving_cny": saving,
            "extra_time_h": extra_time / 60.0 if extra_time is not None else None,
            "time_cost_cny": analysis.get("time_cost_cny"),
            "net_saving_cny": analysis.get("net_saving_cny"),
            "break_even_time_value_cny_per_hour": analysis.get(
                "break_even_time_value_cny_per_hour"
            ),
            "time_value_verdict": analysis.get("verdict"),
            "within_budget": scheme.total_price_cny <= float(budget),
        }
    )

if not rows:
    st.error("所有方案均缺少完整价格/时长信息，无法生成对比。")
    st.stop()

df = pd.DataFrame(rows)
tourist_cities = route.get("tourist_cities", [])
primary = select_primary_schemes(
    schemes,
    tourist_cities,
    limit=3,
    time_value_cny_per_hour=float(time_value),
)
if not primary:
    st.error("当前没有完整价格与时长的可用主推方案。")
    st.stop()

st.subheader("三个主要可选方案")
st.caption(
    "按三种出行侧重点各选一个：省时、综合值、路过旅游城市；三张卡片不重复。"
    "综合值首选 = 在省时首选之外，总价 + 时间价值 × 总耗时最低。"
)
primary_columns = st.columns(len(primary))
for column, (role, scheme) in zip(primary_columns, primary):
    with column:
        with st.container(border=True):
            st.markdown(f"#### {role}")
            st.caption(mode_family(scheme))
            st.markdown(
                "<div style='display:flex;gap:24px;flex-wrap:wrap;margin:4px 0 8px;'>"
                f"<div><div style='color:#6b7280;font-size:0.85rem;'>总价</div>"
                f"<div style='font-size:1.55rem;font-weight:600;line-height:1.3;'>¥{scheme.total_price_cny:.0f}</div></div>"
                f"<div><div style='color:#6b7280;font-size:0.85rem;'>总耗时</div>"
                f"<div style='font-size:1.55rem;font-weight:600;line-height:1.3;'>{format_duration(scheme.total_duration_min)}</div></div>"
                "</div>",
                unsafe_allow_html=True,
            )
            reasons = recommendation_reasons(
                scheme,
                baseline,
                role,
                budget=float(budget),
                tourist_cities=tourist_cities,
                time_value_cny_per_hour=float(time_value),
                primary_schemes=primary,
                all_schemes=schemes,
            )
            st.markdown("**核心推荐理由**")
            for reason in key_reasons(reasons):
                st.markdown(f"- {reason}")
            st.caption("完整理由、行程明细与查询链接见下方。")
            with st.expander("查看完整推荐理由"):
                for reason in reasons:
                    st.markdown(f"- {reason}")
            st.markdown(f"**行程摘要：** {mode_label(scheme)}")
            with st.expander("查看行程与换乘明细"):
                st.caption(scheme_label(scheme))
                render_itinerary(scheme)
            render_query_links(scheme)

primary_ids = {scheme.scheme_id for _, scheme in primary}
secondary = sorted(
    (
        scheme
        for scheme in schemes
        if scheme.scheme_id not in primary_ids
        and scheme.total_price_cny is not None
        and scheme.total_duration_min is not None
    ),
    key=lambda scheme: (
        scheme.total_price_cny,
        scheme.total_duration_min,
        scheme.scheme_id,
    ),
)[:6]

st.subheader("次选方案")
if not secondary:
    st.info("当前没有其他可展示的次选方案。")
else:
    st.caption(
        "其余候选中总价较低的 6 个，按总价从低到高排列；"
        "表中只展示精简对比，完整推荐理由见下方展开区。"
    )
    secondary_rows: list[dict] = []
    secondary_reason_map: dict[str, list[str]] = {}
    verdict_map = {
        "worth": "值得",
        "even": "持平",
        "not_worth": "不值得",
        "no_extra_time": "不增加时间",
        "unavailable": "无法计算",
    }
    for scheme in secondary:
        comparison = compare_to_baseline(scheme, baseline)
        analysis = time_value_analysis(scheme, baseline, float(time_value))
        reasons = recommendation_reasons(
            scheme,
            baseline,
            "次选",
            budget=float(budget),
            tourist_cities=tourist_cities,
            time_value_cny_per_hour=float(time_value),
            primary_schemes=primary,
            all_schemes=schemes,
            secondary_pool=secondary,
        )
        secondary_reason_map[scheme.scheme_id] = reasons
        budget_text = "预算内" if scheme.total_price_cny <= float(budget) else "超预算"
        verdict_text = verdict_map.get(str(analysis.get("verdict")), "无法计算")
        secondary_rows.append(
            {
                "方案": f"{mode_family(scheme)} · {scheme.scheme_id}",
                "总价(元)": round(float(scheme.total_price_cny), 1),
                "总耗时": format_duration(scheme.total_duration_min),
                "较直飞": comparison_summary(comparison),
                "换乘点": "、".join(leg.destination for leg in scheme.legs[:-1]) or "直达",
                "建议": f"{budget_text} · {verdict_text}",
            }
        )
    st.dataframe(pd.DataFrame(secondary_rows), width="stretch", hide_index=True)
    with st.expander("次选方案完整推荐理由"):
        for scheme in secondary:
            st.markdown(f"**{scheme_label(scheme)}**")
            for reason in secondary_reason_map.get(scheme.scheme_id, []):
                st.markdown(f"- {reason}")
    with st.expander("次选方案查询链接"):
        for scheme in secondary:
            st.markdown(f"**{scheme_label(scheme)}**")
            render_query_links(scheme, compact=True)

st.subheader("总体数据图")
chart_df = df[
    ["scheme_id", "scheme_label", "mode_label", "total_price_cny", "total_duration_h", "saving_cny"]
].copy()
chart_df["total_price_cny"] = chart_df["total_price_cny"].astype(float)
chart_df["total_duration_h"] = chart_df["total_duration_h"].astype(float)
chart_df["saving_cny"] = pd.to_numeric(chart_df["saving_cny"], errors="coerce")
st.altair_chart(
    price_vs_duration_chart(chart_df, primary_ids=primary_ids),
    width="stretch",
)
st.caption(
    "每个点是一个满足当前时长、价格和换乘约束的候选方案；横轴为总耗时、纵轴为总价，"
    "较大的描边点表示三个主推方案。此图展示候选方案的价格与耗时分布，不参与三个主推方案的排序。"
)

with st.expander("数据来源、快照与局限"):
    st.write(
        f"- 路线：{route.get('title', route.get('route_id', '-'))}；"
        f"出发日期：{travel_date}；数据版本：{route.get('data_version', '-')}"
    )
    flight_count = sum(1 for segment in day_segments if segment.mode == "flight")
    train_count = sum(1 for segment in day_segments if segment.mode == "train")
    st.write(
        f"- 当日直达原始记录：{len(day_segments)} 条"
        f"（航班 {flight_count} 条、火车 {train_count} 条）。"
    )
    collected_times = sorted(
        segment.collected_at for segment in day_segments if segment.collected_at
    )
    if collected_times:
        st.write(
            f"- 采集时间范围：{collected_times[0]:%Y-%m-%d %H:%M} 至 "
            f"{collected_times[-1]:%Y-%m-%d %H:%M}。"
        )
    st.write(
        f"- 当前来源：{outcome.source_label}（{outcome.source_kind}）；"
        "在线查询的原始响应和标准化结果保存在 `data/cache/`，"
        "已有快照的原始响应保存在路线包的 `raw/` 目录。"
    )
    st.write(
        "- 这里比较的是查询时点的参考价格，不保证库存、退改签或出票；"
        "不构成价格预测、自动购票或实时库存承诺。"
    )
    st.write(
        "- 换乘缓冲是保守规则估算（同场/同站、跨场/跨站），"
        "用于排除明显赶不上下一段的组合，不是航司/铁路的联程保障。"
    )
    if travel_dates:
        st.write(
            f"- 已有 {len(travel_dates)} 个出发日的快照：{', '.join(travel_dates)}；"
            "其他未来日期在“在线查询任意日期”模式下按需查询，并优先复用本地缓存；"
            "结论不应外推到未查询的日期或未采集的路线。"
        )
    else:
        st.write(
            "- 当前为自选始终点/换乘城市的动态路线，没有预置快照；"
            "首次查询调用 FlyAI 在线接口并写入 data/cache/，后续优先复用缓存。"
        )
    st.write(
        "- 始终点候选限定为省会/直辖市或非省会重点城市；"
        "换乘城市为综合交通枢纽或知名旅游城市，与始终点相同的城市会被自动忽略。"
    )
    st.write(
        "- 高德 Web 服务仅提供地点与市内接驳路线估算；配置 AMAP_WEB_KEY 后，"
        "跨站或跨机场换乘会给出文字建议，失败时回退到规则缓冲，不以地图作为主视图。"
    )
