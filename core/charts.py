"""Chart builders for the Streamlit dashboard."""

from __future__ import annotations

import pandas as pd
import altair as alt


def savings_vs_extra_time_chart(df: pd.DataFrame, time_value_cny_per_hour: float) -> alt.Chart:
    """Build the signature chart: savings versus extra travel time."""
    base = alt.Chart(df).mark_circle(size=85, opacity=0.8).encode(
        x=alt.X("extra_time_h:Q", title="相对直飞额外耗时（小时）"),
        y=alt.Y("saving_cny:Q", title="相对直飞节省金额（元）"),
        color=alt.Color("mode_label:N", title="方式"),
        tooltip=[
            alt.Tooltip("scheme_label:N", title="方案"),
            alt.Tooltip("mode_label:N", title="方式"),
            alt.Tooltip("total_price_cny:Q", title="总价（元）"),
            alt.Tooltip("total_duration_h:Q", title="总耗时（小时）"),
            alt.Tooltip("saving_cny:Q", title="节省（元）"),
            alt.Tooltip("extra_time_h:Q", title="额外耗时（小时）"),
            alt.Tooltip("saved_per_hour:Q", title="每多花1小时省（元）"),
        ],
    )
    zero_line = (
        alt.Chart(pd.DataFrame({"y": [0]}))
        .mark_rule(strokeDash=[4, 4], color="#999999")
        .encode(y="y:Q")
    )
    max_x = max(float(df["extra_time_h"].max()), 1.0) if not df.empty else 1.0
    threshold = pd.DataFrame(
        {
            "extra_time_h": [0.0, max_x],
            "threshold_y": [0.0, float(time_value_cny_per_hour) * max_x],
        }
    )
    value_line = (
        alt.Chart(threshold)
        .mark_line(strokeDash=[8, 4], color="#d62728")
        .encode(
            x=alt.X("extra_time_h:Q"),
            y=alt.Y("threshold_y:Q"),
        )
    )
    return (base + zero_line + value_line).interactive()


def price_vs_duration_chart(
    df: pd.DataFrame,
    primary_ids: tuple[str, ...] | list[str] = (),
) -> alt.Chart:
    """Audit chart: every feasible scheme's total price against total time.

    Primary recommendations are drawn larger with a dark outline so they
    stand out from the rest of the candidate cloud.
    """
    chart_df = df.copy()
    if "scheme_id" in chart_df.columns:
        chart_df["is_primary"] = chart_df["scheme_id"].isin(set(primary_ids))
    else:
        chart_df["is_primary"] = False
    encodings = dict(
        x=alt.X("total_duration_h:Q", title="总耗时（小时）"),
        y=alt.Y("total_price_cny:Q", title="总价（元）"),
        color=alt.Color("mode_label:N", title="方式"),
        tooltip=[
            alt.Tooltip("scheme_label:N", title="方案"),
            alt.Tooltip("mode_label:N", title="方式"),
            alt.Tooltip("total_price_cny:Q", title="总价（元）"),
            alt.Tooltip("total_duration_h:Q", title="总耗时（小时）"),
            alt.Tooltip("saving_cny:Q", title="较直飞节省（元）"),
        ],
    )
    base = alt.Chart(chart_df).mark_circle(size=70, opacity=0.55).encode(**encodings)
    highlighted = (
        alt.Chart(chart_df[chart_df["is_primary"]])
        .mark_circle(size=170, opacity=1.0, stroke="#0F172A", strokeWidth=1.5)
        .encode(**encodings)
    )
    return (base + highlighted).interactive()
