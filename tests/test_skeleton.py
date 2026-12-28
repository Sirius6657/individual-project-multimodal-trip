from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loader import DEFAULT_ROUTE_DIR, load_route_pack
from core.metrics import compare_to_baseline
from core.models import Scheme, Segment


def make_segment(segment_id: str, price: float | None, duration: int) -> Segment:
    return Segment(
        segment_id=segment_id,
        origin="沈阳",
        origin_code="SHE",
        origin_type="airport",
        destination="成都",
        destination_code="TFU",
        destination_type="airport",
        mode="flight",
        duration_min=duration,
        price_cny=price,
    )


class SkeletonTests(unittest.TestCase):
    def test_route_pack_loads(self) -> None:
        pack = load_route_pack(DEFAULT_ROUTE_DIR)
        self.assertEqual(pack.route["route_id"], "shenyang_chengdu")
        self.assertGreater(len(pack.segments), 0)
        self.assertTrue(any(segment.origin_name for segment in pack.segments))
        self.assertTrue(any(segment.destination_name for segment in pack.segments))

    def test_scheme_totals_and_missing_price(self) -> None:
        leg = make_segment("S1", 500.0, 120)
        scheme = Scheme(scheme_id="T1", legs=(leg,))
        self.assertEqual(scheme.total_price_cny, 500.0)
        missing = Scheme(scheme_id="T2", legs=(make_segment("S2", None, 120),))
        self.assertIsNone(missing.total_price_cny)

    def test_baseline_comparison(self) -> None:
        baseline = Scheme(scheme_id="B", legs=(make_segment("B1", 1000.0, 300),))
        candidate = Scheme(
            scheme_id="C",
            legs=(make_segment("C1", 400.0, 600),),
        )
        result = compare_to_baseline(candidate, baseline)
        self.assertEqual(result["saving_cny"], 600.0)
        self.assertEqual(result["extra_time_min"], 300.0)
        self.assertEqual(result["saved_per_hour"], 120.0)


if __name__ == "__main__":
    unittest.main()
