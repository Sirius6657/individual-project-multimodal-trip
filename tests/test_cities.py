from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.cities import (
    CITY_NAMES,
    HUB_NAMES,
    MAX_HUBS,
    build_online_route,
    normalize_hubs,
    snapshot_route_config,
)
from core.loader import load_route_pack
from core.online import QueryService
from test_online import FakeProvider


class CityCatalogTests(unittest.TestCase):
    def test_city_catalog_is_bounded_and_unique(self):
        self.assertGreaterEqual(len(CITY_NAMES), 50)
        self.assertLessEqual(len(CITY_NAMES), 100)
        self.assertEqual(len(CITY_NAMES), len(set(CITY_NAMES)))
        self.assertIn("沈阳", CITY_NAMES)
        self.assertIn("成都", CITY_NAMES)
        self.assertNotIn("桂林", CITY_NAMES)  # tourist hub, not an endpoint option

    def test_hubs_remove_endpoints_and_cap_selection(self):
        hubs = normalize_hubs(
            "北京",
            "上海",
            ["北京", "上海", "西安", "杭州", "武汉", "深圳", "成都", "重庆"],
        )
        self.assertNotIn("北京", hubs)
        self.assertNotIn("上海", hubs)
        self.assertLessEqual(len(hubs), MAX_HUBS)
        self.assertEqual(len(hubs), len(set(hubs)))

    def test_dynamic_route_has_direct_and_hub_query_legs(self):
        route = build_online_route("北京", "上海", ["杭州", "西安"])
        self.assertEqual(route["origin"]["city"], "北京")
        self.assertEqual(route["destination"]["city"], "上海")
        self.assertEqual([hub["city"] for hub in route["hubs"]], ["杭州", "西安"])
        self.assertEqual(route["travel_dates"], [])
        self.assertEqual(route["max_legs"], 2)
        # direct flight/train + 2 hubs x 2 directions x 2 modes
        self.assertEqual(len(route["query_legs"]), 2 + 2 * 2 * 2)
        labels = [leg["label"] for leg in route["query_legs"]]
        self.assertEqual(len(labels), len(set(labels)))
        kinds = {leg["kind"] for leg in route["query_legs"]}
        self.assertEqual(kinds, {"flight", "train"})

    def test_dynamic_route_uses_all_selected_hubs(self):
        route = build_online_route("沈阳", "成都", ["北京", "上海", "广州"])
        self.assertEqual(
            {hub["city"] for hub in route["hubs"]},
            {"北京", "上海", "广州"},
        )
        self.assertIn("上海", route["tourist_cities"])

    def test_snapshot_route_filters_hubs_and_query_legs(self):
        base = load_route_pack().route
        route = snapshot_route_config(base, ["北京"])
        self.assertEqual([hub["city"] for hub in route["hubs"]], ["北京"])
        self.assertTrue(route["query_legs"])
        self.assertTrue(all(
            "北京" in {leg["origin"], leg["destination"]}
            or {leg["origin"], leg["destination"]} == {"沈阳", "成都"}
            for leg in route["query_legs"]
        ))

    def test_dynamic_route_uses_online_provider_and_cache(self):
        route = build_online_route("北京", "上海", ["杭州"])
        provider = FakeProvider()
        with tempfile.TemporaryDirectory() as tmp:
            service = QueryService(
                cache_root=Path(tmp),
                provider=provider,
                route=route,
            )
            self.assertEqual(service.static_dates, [])
            outcome = service.get_segments("2027-02-10")
            self.assertEqual(outcome.source_kind, "online")
            # direct flight/train + 1 hub x 2 directions x 2 modes
            self.assertEqual(len(provider.calls), 6)
            self.assertEqual(outcome.route_id, route["route_id"])
            cached = service.get_segments("2027-02-10")
            self.assertEqual(cached.source_kind, "cache")


if __name__ == "__main__":
    unittest.main()
