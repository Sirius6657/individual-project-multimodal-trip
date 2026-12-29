"""Shared human-readable formatting and query-link helpers."""

from __future__ import annotations

import re
from typing import Iterable
from urllib.parse import urlencode

from .models import Segment, Scheme


def format_duration(minutes: int | float | None) -> str:
    """Format a duration as hours/minutes, never as a raw minute count only."""
    if minutes is None:
        return "时间未知"
    total = int(round(float(minutes)))
    sign = "-" if total < 0 else ""
    total = abs(total)
    hours, mins = divmod(total, 60)
    if hours and mins:
        return f"{sign}{hours}小时{mins}分钟"
    if hours:
        return f"{sign}{hours}小时"
    return f"{sign}{mins}分钟"


def is_rail_transfer(leg: Segment) -> bool:
    return (
        leg.mode == "train"
        and (
            leg.journey_type == "中转"
            or " + " in leg.service_no
            or "→" in leg.service_no
        )
    )


def is_rail_high_speed(leg: Segment) -> bool:
    if leg.mode != "train":
        return False
    import re

    services = [
        part.strip()
        for part in re.split(r"\s*(?:\+|→)\s*", leg.service_no)
        if part.strip()
    ]
    if any(re.match(r"[GDC]\d", service) for service in services):
        return True
    text = f"{leg.service_no} {leg.carrier}"
    return any(keyword in text for keyword in ("高铁", "动车", "城际"))


def leg_mode_label(leg: Segment) -> str:
    if leg.mode == "flight":
        return "航班"
    if is_rail_transfer(leg):
        return "铁路中转（含高铁/动车）" if is_rail_high_speed(leg) else "铁路中转"
    if is_rail_high_speed(leg):
        return "高铁/动车"
    return "普通铁路"


def _station_query_name(name: str, city: str) -> str:
    value = (name or city or "").strip()
    if value.endswith("站"):
        value = value[:-1]
    return value


def build_12306_url(leg: Segment) -> str:
    """Build an official 12306 query link for one rail leg."""
    params = {
        "linktypeid": "dc",
        "fs": _station_query_name(leg.origin_name, leg.origin),
        "ts": _station_query_name(leg.destination_name, leg.destination),
        "date": leg.travel_date or "",
        "flag": "N,N,Y",
    }
    return "https://kyfw.12306.cn/otn/leftTicket/init?" + urlencode(params)


def scheme_query_links(scheme: Scheme) -> list[tuple[str, str, str]]:
    """Return (kind, label, url) for every queryable leg in a scheme.

    Rail legs link to 12306; flight legs use the recorded source page as a
    temporary link and are explicitly marked as still under discussion.
    """
    links: list[tuple[str, str, str]] = []
    for leg in scheme.legs:
        if leg.mode == "train":
            links.append(
                (
                    "rail",
                    f"12306 查询：{_station_query_name(leg.origin_name, leg.origin)} → "
                    f"{_station_query_name(leg.destination_name, leg.destination)}",
                    build_12306_url(leg),
                )
            )
        elif leg.source_url:
            links.append(
                (
                    "flight",
                    f"航班来源页（链接待商讨）：{leg.service_no or '航班'}",
                    leg.source_url,
                )
            )
        else:
            links.append(("flight", f"航班查询链接待商讨：{leg.service_no or '航班'}", ""))
    return links


def links_markdown(links: Iterable[tuple[str, str, str]]) -> str:
    parts = []
    for _kind, label, url in links:
        if url:
            parts.append(f"[{label}]({url})")
        else:
            parts.append(label)
    return " · ".join(parts)
