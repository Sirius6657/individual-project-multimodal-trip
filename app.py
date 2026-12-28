from __future__ import annotations

import os
from datetime import date

import pandas as pd
import streamlit as st

from core.charts import savings_vs_extra_time_chart
from core.explain import explain_scheme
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
        help="你愿意为少花 1 小时多支付的金额。",
    )
    max_transfers = st.slider(
        "最多换乘次数",
        min_value=0,
        max_value=1,
        value=1,
        help="0=只看直达；1=允许一次换乘。",
    )
    if len(travel_dates) == 1:
        st.caption(f"当前仅接入 {len(travel_dates)} 个出发日的快照。")
    st.divider()
    st.caption(
        "数据版本：" + str(route.get("data_version", "-"))
    )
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
    return " → ".join("航班" if leg.mode == "flight" else "火车" for leg in scheme.legs)


def scheme_label(scheme: Scheme) -> str:
    services = " + ".join(leg.service_no or "未命名" for leg in scheme.legs)
    return f"{scheme.scheme_id} · {mode_label(scheme)} · {services}"


rows: list[dict] = []
comparison_by_id: dict[str, dict] = {}
for scheme in schemes:
    if scheme.total_price_cny is None or scheme.total_duration_min is None:
        continue
    comparison = compare_to_baseline(scheme, baseline)
    comparison_by_id[scheme.scheme_id] = comparison
    saving = comparison["saving_cny"]
    extra_time = comparison["extra_time_min"]
    saved_per_hour = comparison["saved_per_hour"]
    if saved_per_hour is not None and (
        saved_per_hour == float("inf") or saved_per_hour != saved_per_hour
    ):
        saved_per_hour = None
    effective_cost = (
        scheme.total_price_cny
        + float(time_value) * (scheme.total_duration_min / 60.0)
    )
    if extra_time is not None and extra_time <= 0:
        time_judgement = "不慢于直飞"
    elif saved_per_hour is not None and saved_per_hour >= float(time_value):
        time_judgement = "值得多花时间"
    else:
        time_judgement = "时间价值不划算"
    rows.append(
        {
            "scheme_id": scheme.scheme_id,
            "scheme_label": scheme_label(scheme),
            "mode_label": mode_label(scheme),
            "total_price_cny": scheme.total_price_cny,
            "total_duration_h": scheme.total_duration_min / 60.0,
            "saving_cny": saving,
            "extra_time_h": (
                extra_time / 60.0 if extra_time is not None else None
            ),
            "saved_per_hour": saved_per_hour,
            "effective_cost": effective_cost,
            "within_budget": scheme.total_price_cny <= float(budget),
            "time_judgement": time_judgement,
        }
    )

if not rows:
    st.error("所有方案均缺少完整价格/时长信息，无法生成对比。")
    st.stop()

df = pd.DataFrame(rows).sort_values("effective_cost").reset_index(drop=True)
scheme_by_label = {scheme_label(scheme): scheme for scheme in schemes}
recommended_label = df.iloc[0]["scheme_label"]
recommended = scheme_by_label[recommended_label]
recommended_comparison = comparison_by_id[recommended.scheme_id]

st.subheader("决策结论")
kpi1, kpi2, kpi3, kpi4 = st.columns(4)
baseline_leg = baseline.legs[0]
kpi1.metric(
    "直飞基线最低价",
    f"{baseline.total_price_cny:.0f} 元",
    f"{baseline_leg.service_no} · {baseline.total_duration_min / 60:.1f} 小时",
)
kpi2.metric(
    "推荐方案（按综合成本）",
    f"{recommended.total_price_cny:.0f} 元",
    f"{mode_label(recommended)} · 综合成本 {df.iloc[0]['effective_cost']:.0f} 元",
)
saving_value = recommended_comparison.get("saving_cny")
extra_value = recommended_comparison.get("extra_time_min")
kpi3.metric(
    "相对直飞节省",
    f"{saving_value:.0f} 元" if saving_value is not None else "无法计算",
    (
        f"额外耗时 {extra_value / 60:.1f} 小时"
        if extra_value is not None
        else "无基线"
    ),
)
kpi4.metric(
    "心理价位判断",
    f"{recommended.total_price_cny:.0f} / {budget:.0f} 元",
    "预算内" if recommended.total_price_cny <= float(budget) else "超出预算",
)
st.caption(
    f"综合成本 = 总价 + 时间价值 × 总耗时；当前时间价值为 {time_value:.0f} 元/小时。"
    "直飞基线只是“最低价直飞”，不是所有方式中的最低价。"
)

st.subheader("核心图：多花时间，能省多少钱？")
chart_df = df[
    [
        "scheme_label",
        "mode_label",
        "total_price_cny",
        "total_duration_h",
        "saving_cny",
        "extra_time_h",
        "saved_per_hour",
    ]
].copy()
chart_df["total_price_cny"] = chart_df["total_price_cny"].astype(float)
chart_df["total_duration_h"] = chart_df["total_duration_h"].astype(float)
chart_df["saving_cny"] = chart_df["saving_cny"].astype(float)
chart_df["extra_time_h"] = chart_df["extra_time_h"].astype(float)
chart_df["saved_per_hour"] = pd.to_numeric(
    chart_df["saved_per_hour"], errors="coerce"
)
st.altair_chart(
    savings_vs_extra_time_chart(chart_df, float(time_value)),
    width="stretch",
)
st.caption(
    "红色虚线是时间价值线：点在线上方，表示省下的钱超过多花时间的机会成本。"
    "横轴为相对直飞基线的额外耗时，纵轴为相对直飞节省的票价。"
)

st.subheader("候选方案")
display_df = df[
    [
        "scheme_label",
        "mode_label",
        "total_price_cny",
        "total_duration_h",
        "saving_cny",
        "extra_time_h",
        "saved_per_hour",
        "effective_cost",
        "within_budget",
        "time_judgement",
    ]
].rename(
    columns={
        "scheme_label": "方案",
        "mode_label": "方式",
        "total_price_cny": "总价(元)",
        "total_duration_h": "总耗时(h)",
        "saving_cny": "较直飞节省(元)",
        "extra_time_h": "额外耗时(h)",
        "saved_per_hour": "每多花1小时省(元/h)",
        "effective_cost": "综合成本(元)",
        "within_budget": "预算内",
        "time_judgement": "时间价值判断",
    }
)
display_df = display_df.round(
    {
        "总价(元)": 1,
        "总耗时(h)": 2,
        "较直飞节省(元)": 1,
        "额外耗时(h)": 2,
        "每多花1小时省(元/h)": 1,
        "综合成本(元)": 1,
    }
)
st.dataframe(display_df, width="stretch", hide_index=True)
st.caption(
    f"共 {len(df)} 个可用候选方案；按“总价 + 时间价值 × 总耗时”的综合成本从低到高排序。"
)

st.subheader("方案详情")
selected_label = st.selectbox(
    "选择方案查看分段时刻与换乘信息",
    options=df["scheme_label"].tolist(),
    index=0,
)
selected = scheme_by_label[selected_label]
selected_comparison = comparison_by_id[selected.scheme_id]

detail_col1, detail_col2 = st.columns([1.2, 1])
with detail_col1:
    st.markdown(f"**{selected_label}**")
    for index, leg in enumerate(selected.legs, start=1):
        mode_text = "航班" if leg.mode == "flight" else "火车"
        depart = leg.depart_time.strftime("%m-%d %H:%M") if leg.depart_time else "-"
        arrive = leg.arrive_time.strftime("%m-%d %H:%M") if leg.arrive_time else "-"
        st.markdown(
            f"{index}. **{mode_text} {leg.service_no}** · {leg.origin}（{leg.origin_code}）"
            f" → {leg.destination}（{leg.destination_code}）"
        )
        st.write(
            f"{depart} → {arrive} · {leg.duration_min} 分钟 · ¥{leg.price_cny:.0f}"
        )
        if leg.collected_at:
            st.caption(f"来源：{leg.source} · 采集于 {leg.collected_at:%Y-%m-%d %H:%M}")
        if index < len(selected.legs):
            next_leg = selected.legs[index]
            wait = transfer_wait_minutes(leg, next_leg)
            required = required_transfer_minutes(leg, next_leg)
            st.info(
                f"换乘点：{leg.destination}；实际等待 {wait} 分钟，"
                f"当前规则的最小缓冲 {required} 分钟。"
                "换乘时间与行李/值机要求请以实际票务规则为准。"
            )

with detail_col2:
    st.markdown("**为什么是它？**")
    st.write(
        explain_scheme(
            selected,
            baseline,
            selected_comparison,
            float(time_value),
        )
    )
    st.markdown("**数据与口径**")
    st.write(
        f"总价 ¥{selected.total_price_cny:.0f} · 总耗时 "
        f"{selected.total_duration_min / 60:.1f} 小时 · 换乘 "
        f"{max(0, len(selected.legs) - 1)} 次"
    )
    st.write(
        f"预算：{'在心理价位内' if selected.total_price_cny <= float(budget) else '超出心理价位'}；"
        f"时间价值阈值：{time_value:.0f} 元/小时"
    )
    st.caption(
        "以上数字全部来自当前快照和已保存的路线记录；没有调用 LLM 生成价格或隐藏排序。"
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
