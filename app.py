from __future__ import annotations

import streamlit as st

from core.loader import DEFAULT_ROUTE_DIR, load_route_pack

st.set_page_config(
    page_title="多模式城际出行决策看板",
    page_icon="🧭",
    layout="wide",
)

st.title("多模式城际出行方案的比较与推荐")
st.caption("以沈阳—成都为案例 · 框架可配置其他路线 · 当前阶段：仓库骨架，等待接入数据")

with st.sidebar:
    st.header("我的条件")
    st.caption("数据接入后启用输入")
    st.selectbox("出发日期", ["待接入数据"], disabled=True)
    st.number_input("心理价位（元）", min_value=0.0, value=1200.0, step=50.0, disabled=True)
    st.number_input("时间价值（元/小时）", min_value=0.0, value=30.0, step=5.0, disabled=True)
    st.slider("最多换乘次数", 0, 1, 1, disabled=True)

try:
    pack = load_route_pack(DEFAULT_ROUTE_DIR)
    route = pack.route
    st.success(
        f"路线包已加载：{route.get('title', route.get('route_id', '未命名'))}"
        f"（数据状态：{route.get('data_version', '未知')}）"
    )
    col1, col2, col3 = st.columns(3)
    col1.metric("路线", route.get("route_id", "-"))
    col2.metric("已接入交通记录", len(pack.segments))
    col3.metric("出发日期", len(route.get("travel_dates", [])))
except Exception as exc:  # pragma: no cover - visible only in Streamlit
    st.error(f"路线包加载失败：{exc}")

st.info("当前是骨架版本：数据、方案生成、指标计算和图表将在下一步接入。")

st.subheader("网页计划呈现")
left, middle, right = st.columns(3)
with left:
    st.markdown("**① 结论卡**\n\n直飞基线、推荐方案、节省金额、额外耗时、心理价位判断")
with middle:
    st.markdown("**② 主图与方案表**\n\n额外耗时—节省金额散点图；方式序列、总价、耗时、风险")
with right:
    st.markdown("**③ 方案详情**\n\n分段时刻、换乘缓冲、价格来源、数据采集时间与局限")
