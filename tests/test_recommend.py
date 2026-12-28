from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.models import Scheme, Segment
from core.recommend import (
    mode_family,
    recommendation_reasons,
    select_primary_schemes,
)


def leg(
    segment_id: str,
    mode: str,
    origin: str,
    origin_code: str,
    destination: str,
    destination_code: str,
    depart: str,
    arrive: str,
    duration: int,
    price: float,
) -> Segment:
    return Segment(
        segment_id=segment_id,
        origin=origin,
        origin_code=origin_code,
        origin_type="airport" if mode == "flight" else "station",
        origin_name="测试机场" if mode == "flight" else "测试站",
        destination=destination,
        destination_code=destination_code,
        destination_type="airport" if mode == "flight" else "station",
        destination_name="到达机场" if mode == "flight" else "到达站",
        mode=mode,
        service_no=segment_id,
        depart_time=datetime.fromisoformat(depart),
        arrive_time=datetime.fromisoformat(arrive),
        duration_min=duration,
        price_cny=price,
    )


class RecommendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fastest = Scheme(
            "fastest",
            (
                leg(
                    "FAST",
                    "flight",
                    "沈阳",
                    "SHE",
                    "成都",
                    "TFU",
                    "2027-01-10 08:00:00",
                    "2027-01-10 13:00:00",
                    300,
                    900,
                ),
            ),
        )
        self.cheapest = Scheme(
            "cheapest",
            (
                leg(
                    "C-FIRST",
                    "train",
                    "沈阳",
                    "SYT",
                    "北京",
                    "BJP",
                    "2027-01-10 08:00:00",
                    "2027-01-10 12:00:00",
                    240,
                    300,
                ),
                leg(
                    "C-SECOND",
                    "flight",
                    "北京",
                    "PEK",
                    "成都",
                    "TFU",
                    "2027-01-10 15:00:00",
                    "2027-01-10 19:00:00",
                    240,
                    200,
                ),
            ),
            transfer_buffer_min=180,
        )
        self.tourist = Scheme(
            "tourist",
            (
                leg(
                    "T-FIRST",
                    "flight",
                    "沈阳",
                    "SHE",
                    "西安",
                    "XIY",
                    "2027-01-10 08:00:00",
                    "2027-01-10 10:00:00",
                    120,
                    350,
                ),
                leg(
                    "T-SECOND",
                    "flight",
                    "西安",
                    "XIY",
                    "成都",
                    "TFU",
                    "2027-01-10 12:00:00",
                    "2027-01-10 14:00:00",
                    120,
                    300,
                ),
            ),
            transfer_buffer_min=120,
        )
        self.baseline = self.fastest

    def test_selects_three_distinct_roles(self) -> None:
        primary = select_primary_schemes(
            [self.tourist, self.cheapest, self.fastest],
            tourist_cities=["北京", "西安"],
        )
        self.assertEqual(len(primary), 3)
        roles = [role for role, _ in primary]
        self.assertEqual(roles, ["省时首选", "性价比首选", "路过旅游城市"])
        self.assertEqual(len({scheme.scheme_id for _, scheme in primary}), 3)

    def test_reasons_are_concrete(self) -> None:
        reasons = recommendation_reasons(
            self.tourist,
            self.baseline,
            "路过旅游城市",
            budget=1000,
            tourist_cities=["北京", "西安"],
        )
        joined = " ".join(reasons)
        self.assertIn("路过旅游城市", joined)
        self.assertIn("西安", joined)
        self.assertIn("等待 120 分钟", joined)
        self.assertIn("心理价位", joined)

    def test_mode_family(self) -> None:
        self.assertEqual(mode_family(self.fastest), "直飞")
        self.assertEqual(mode_family(self.cheapest), "空铁联运")
        self.assertEqual(mode_family(self.tourist), "双飞中转")


if __name__ == "__main__":
    unittest.main()
