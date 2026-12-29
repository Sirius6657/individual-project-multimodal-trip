"""AMap Web Service client for transfer/location advice.

This module talks to the server-side AMap Web Service API only.  A client needs
an ``AMap Web Service`` key (the local plugin's JS API key is a different
platform and cannot be used here).  It never includes the key in returned data
or error messages.
"""

from __future__ import annotations

from typing import Any

import requests

AMAP_BASE_URL = "https://restapi.amap.com/v3"
DEFAULT_TIMEOUT_SECONDS = 12.0


class AmapError(RuntimeError):
    """Raised when AMap rejects a request or returns no usable result."""


class AmapClient:
    """Small, inspectable wrapper around the AMap Web Service endpoints."""

    def __init__(self, api_key: str, *, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        key = (api_key or "").strip()
        if not key:
            raise AmapError("缺少高德 Web 服务 Key（AMAP_WEB_KEY）")
        self._api_key = key
        self._timeout = timeout

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        query = dict(params)
        query["key"] = self._api_key
        query["output"] = "JSON"
        try:
            response = requests.get(
                f"{AMAP_BASE_URL}/{path.lstrip('/')}",
                params=query,
                timeout=self._timeout,
            )
        except requests.RequestException as exc:
            raise AmapError("高德接口网络请求失败") from exc
        if response.status_code != 200:
            raise AmapError(f"高德接口 HTTP {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise AmapError("高德接口返回了无效 JSON") from exc
        if str(data.get("status")) != "1":
            info = data.get("info") or "未知错误"
            infocode = data.get("infocode") or ""
            suffix = f"（{infocode}）" if infocode else ""
            raise AmapError(f"高德接口返回错误：{info}{suffix}")
        return data

    def locate(self, name: str, city: str) -> dict[str, str]:
        """Resolve a station/airport name to a ``lng,lat`` location."""
        name = (name or "").strip()
        city = (city or "").strip()
        if not name:
            raise AmapError("地点名称为空")

        data = self._get(
            "geocode/geo",
            {"address": name, "city": city},
        )
        geocodes = data.get("geocodes") or []
        if geocodes and geocodes[0].get("location"):
            first = geocodes[0]
            return {
                "location": str(first["location"]),
                "name": name,
                "address": str(first.get("formatted_address") or ""),
            }

        data = self._get(
            "place/text",
            {
                "keywords": name,
                "city": city,
                "citylimit": "true",
                "offset": 1,
            },
        )
        pois = data.get("pois") or []
        if pois and pois[0].get("location"):
            first = pois[0]
            return {
                "location": str(first["location"]),
                "name": str(first.get("name") or name),
                "address": str(first.get("address") or ""),
            }
        raise AmapError(f"高德未找到地点：{city} {name}")

    def _route_transit(self, origin: str, destination: str, city: str) -> dict[str, Any]:
        data = self._get(
            "direction/transit/integrated",
            {
                "origin": origin,
                "destination": destination,
                "city": city,
                "cityd": city,
                "strategy": 0,
                "nightflag": 0,
            },
        )
        route = data.get("route") or {}
        transits = route.get("transits") or []
        if not transits:
            raise AmapError("高德未返回公共交通路线")
        first = transits[0]
        duration = first.get("duration")
        if duration is None:
            raise AmapError("高德公共交通路线缺少耗时")
        return {
            "mode": "transit",
            "mode_label": "地铁/公交",
            "duration_min": max(1, round(float(duration) / 60)),
            "distance_km": round(float(first.get("distance") or 0) / 1000, 1),
        }

    def _route_driving(self, origin: str, destination: str) -> dict[str, Any]:
        data = self._get(
            "direction/driving",
            {"origin": origin, "destination": destination, "strategy": 0},
        )
        route = data.get("route") or {}
        paths = route.get("paths") or []
        if not paths:
            raise AmapError("高德未返回驾车路线")
        first = paths[0]
        duration = first.get("duration")
        if duration is None:
            raise AmapError("高德驾车路线缺少耗时")
        return {
            "mode": "driving",
            "mode_label": "驾车/打车",
            "duration_min": max(1, round(float(duration) / 60)),
            "distance_km": round(float(first.get("distance") or 0) / 1000, 1),
        }

    def transfer_advice(
        self,
        origin_name: str,
        destination_name: str,
        city: str,
        *,
        prefer: str = "transit",
    ) -> dict[str, Any]:
        """Return a small text-oriented advice packet for a local transfer."""
        origin = self.locate(origin_name, city)
        destination = self.locate(destination_name, city)
        if origin["location"] == destination["location"]:
            return {
                "available": True,
                "same_place": True,
                "mode": "same_place",
                "mode_label": "同地点/步行",
                "duration_min": 0,
                "distance_km": 0.0,
                "origin_name": origin["name"],
                "destination_name": destination["name"],
                "origin_address": origin.get("address", ""),
                "destination_address": destination.get("address", ""),
            }

        errors: list[str] = []
        order = ("transit", "driving") if prefer == "transit" else ("driving", "transit")
        for method in order:
            try:
                if method == "transit":
                    route = self._route_transit(
                        origin["location"], destination["location"], city
                    )
                else:
                    route = self._route_driving(origin["location"], destination["location"])
            except AmapError as exc:
                errors.append(str(exc))
                continue
            return {
                "available": True,
                "same_place": False,
                "origin_name": origin["name"],
                "destination_name": destination["name"],
                "origin_address": origin.get("address", ""),
                "destination_address": destination.get("address", ""),
                **route,
            }
        raise AmapError("；".join(errors) or "未获取到高德换乘路线")
