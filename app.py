from __future__ import annotations

import os
from datetime import date

import pandas as pd
import streamlit as st

from core.charts import price_vs_duration_chart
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
from core.metrics import compare_to_baseline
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
    page_title="多模式城际出行决策看板",
    page_icon="🧭",
    layout="wide",
)

st.title("多模式城际出行方案的比较与推荐")
st.caption(
    "以沈阳—成都为案例 · 框架与数据按路线包组织 · 支持查询快照与按需在线查询，不是实时订票系统"
)


def _get_flyai_secret() -> str | None:
    try:
        value = st.secrets.get("FLYAI_API_KEY")
    except Exception:
        value = None
    value = value or os.environ.get("FLYAI_API_KEY")
    return str(value).strip() if value else None


def _build_query_service() -> QueryService:
    local_provider = FlyAICliProvider()
    if local_provider.available():
        return QueryService(DEFAULT_ROUTE_DIR, provider=local_provider)
    cloud_provider = FlyAINodeProvider(api_key=_get_flyai_secret())
    return QueryService(DEFAULT_ROUTE_DIR, provider=cloud_provider)


try:
    service = _build_query_service()
except Exception as exc:  # pragma: no cover - visible only in Streamlit
    st.error(f"路线包加载失败：{exc}")
    st.stop()

route = service.route
travel_dates = service.static_dates

with st.sidebar:
    st.header("我的条件")
    if not travel_dates:
        st.error("当前路线包没有可用出发日期")
        st.stop()
    date_mode = st.radio(
        "日期来源",
        ["已有快照", "在线查询任意日期"],
        index=0,
    )
    refresh_online = False
    if date_mode == "已有快照":
        travel_date = st.selectbox("出发日期", travel_dates)
        active_date = travel_date
    else:
        today = date.today()
        default_date = date.fromisoformat(travel_dates[0])
        if default_date < today:
            default_date = today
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
            st.session_state["query_date"] = picked_date.isoformat()
        active_date = str(st.session_state.get("query_date", default_date.isoformat()))
        if active_date not in travel_dates:
            st.caption("先读本地缓存；没有缓存时调用 FlyAI 在线查询并生成方案。")
    st.caption("已有快照：" + "、".join(travel_dates))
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
        help="当前版本暂保留该参数，主推方案暂不按它排序；后续再调整。",
    )
    max_transfers = st.slider(
        "最多换乘次数",
        min_value=0,
        max_value=1,
        value=1,
        help="0=只看直达；1=允许一次换乘。",
    )
    st.caption("当前版本的主推方案不按时间价值排序；时间价值参数仅暂时保留。")
    if len(travel_dates) == 1:
        st.caption(f"当前仅接入 {len(travel_dates)} 个出发日的快照。")
    st.divider()
    st.caption("数据版本：" + str(route.get("data_version", "-")))
    st.caption("金额来自已有快照或本次在线查询结果；价格以实际购票时为准。")

try:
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
st.caption(f"当前数据来源：{outcome.source_label} · 出发日期：{travel_date}")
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


rows: list[dict] = []
for scheme in schemes:
    if scheme.total_price_cny is None or scheme.total_duration_min is None:
        continue
    comparison = compare_to_baseline(scheme, baseline)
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
            "within_budget": scheme.total_price_cny <= float(budget),
        }
    )

if not rows:
    st.error("所有方案均缺少完整价格/时长信息，无法生成对比。")
    st.stop()

df = pd.DataFrame(rows)
tourist_cities = route.get("tourist_cities", [])
primary = select_primary_schemes(schemes, tourist_cities, limit=3)
if not primary:
    st.error("当前没有完整价格与时长的可用主推方案。")
    st.stop()

st.subheader("三个主要可选方案")
st.caption(
    "按不同的出行侧重点各选一个：省时、性价比、路过旅游城市；"
    "性价比 = 在总耗时不超过最快方案 1.5 倍的候选中选总价最低。"
    "不是用单一综合分数排序。空白地点名表示数据源未提供该字段。"
)
primary_columns = st.columns(len(primary))
for column, (role, scheme) in zip(primary_columns, primary):
    with column:
        with st.container(border=True):
            st.markdown(f"### {role}")
            st.markdown(
                f"**{mode_family(scheme)}** · 总价 ¥{scheme.total_price_cny:.0f} · "
                f"总耗时 {format_duration(scheme.total_duration_min)}"
            )
            st.caption(scheme_label(scheme))
            for reason in recommendation_reasons(
                scheme,
                baseline,
                role,
                budget=float(budget),
                tourist_cities=tourist_cities,
            ):
                st.markdown(f"- {reason}")
            st.markdown("**行程与换乘**")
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
    st.caption("其余候选中总价较低的 6 个，按总价从低到高排列。")
    secondary_rows: list[dict] = []
    for scheme in secondary:
        comparison = compare_to_baseline(scheme, baseline)
        reasons = recommendation_reasons(
            scheme,
            baseline,
            "次选",
            budget=float(budget),
            tourist_cities=tourist_cities,
        )
        secondary_rows.append(
            {
                "方案": f"{mode_family(scheme)} · {scheme.scheme_id}",
                "服务": " + ".join(leg.service_no or "未命名" for leg in scheme.legs),
                "总价(元)": round(float(scheme.total_price_cny), 1),
                "总耗时": format_duration(scheme.total_duration_min),
                "较直飞节省(元)": (
                    round(float(comparison["saving_cny"]), 1)
                    if comparison.get("saving_cny") is not None
                    else None
                ),
                "换乘点": "、".join(leg.destination for leg in scheme.legs[:-1]) or "无",
                "预算内": "是" if scheme.total_price_cny <= float(budget) else "否",
                "简要理由": "；".join(reasons[:2]),
            }
        )
    st.dataframe(pd.DataFrame(secondary_rows), width="stretch", hide_index=True)
    with st.expander("次选方案查询链接"):
        for scheme in secondary:
            st.markdown(f"**{scheme_label(scheme)}**")
            render_query_links(scheme, compact=True)

st.subheader("总体数据图（仅作数据真实性参考）")
chart_df = df[
    ["scheme_label", "mode_label", "total_price_cny", "total_duration_h", "saving_cny"]
].copy()
chart_df["total_price_cny"] = chart_df["total_price_cny"].astype(float)
chart_df["total_duration_h"] = chart_df["total_duration_h"].astype(float)
chart_df["saving_cny"] = pd.to_numeric(chart_df["saving_cny"], errors="coerce")
st.altair_chart(price_vs_duration_chart(chart_df), width="stretch")
st.caption(
    "每个点是一个满足当前时长、价格和换乘约束的候选方案；横轴为总耗时、纵轴为总价。"
    "此图只用于核对数据分布与结果真实性，不参与三个主推方案的排序。"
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
    st.write(
        f"- 已有 {len(travel_dates)} 个出发日的快照：{', '.join(travel_dates)}；"
        "其他未来日期在“在线查询任意日期”模式下按需查询，并优先复用本地缓存；"
        "结论不应外推到未查询的日期或未采集的路线。"
    )
    st.write(
        "- 当前输出只展示机场/车站名称、代码和城市，不包含高德地图坐标、地址或道路距离；"
        "高德接入留待后续迭代。"
    )
