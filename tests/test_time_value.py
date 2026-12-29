from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.metrics import (
    generalized_cost_cny,
    time_value_analysis,
)
from core.models import Scheme, Segment


def make_scheme(scheme_id: str, price: float | None, duration: int) -> Scheme:
    leg = Segment(
        segment_id=f"{scheme_id}-1",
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
    return Scheme(scheme_id=scheme_id, legs=(leg,))


class TimeValueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.baseline = make_scheme("baseline", 1000.0, 300)
        self.slower_cheaper = make_scheme("slower-cheaper", 400.0, 600)

    def test_generalized_cost_uses_total_price_and_total_time(self) -> None:
        self.assertEqual(
            generalized_cost_cny(self.slower_cheaper, 30),
            400.0 + 30.0 * (600 / 60.0),
        )
        self.assertIsNone(generalized_cost_cny(make_scheme("missing", None, 300), 30))

    def test_net_saving_and_break_even(self) -> None:
        result = time_value_analysis(self.slower_cheaper, self.baseline, 30)
        self.assertEqual(result["saving_cny"], 600.0)
        self.assertEqual(result["extra_time_min"], 300.0)
        self.assertEqual(result["time_cost_cny"], 150.0)
        self.assertEqual(result["net_saving_cny"], 450.0)
        self.assertEqual(result["break_even_time_value_cny_per_hour"], 120.0)
        self.assertEqual(result["verdict"], "worth")

    def test_net_saving_becomes_even_or_negative_at_higher_time_value(self) -> None:
        even = time_value_analysis(self.slower_cheaper, self.baseline, 120)
        self.assertEqual(even["net_saving_cny"], 0.0)
        self.assertEqual(even["verdict"], "even")
        bad = time_value_analysis(self.slower_cheaper, self.baseline, 150)
        self.assertEqual(bad["net_saving_cny"], -150.0)
        self.assertEqual(bad["verdict"], "not_worth")

    def test_faster_but_more_expensive_can_still_be_worth_it(self) -> None:
        faster_expensive = make_scheme("faster-expensive", 1100.0, 240)
        result = time_value_analysis(faster_expensive, self.baseline, 300)
        self.assertEqual(result["time_cost_cny"], -300.0)
        self.assertEqual(result["net_saving_cny"], 200.0)
        self.assertEqual(result["verdict"], "worth")

    def test_zero_extra_time_does_not_create_infinite_break_even(self) -> None:
        same_time_cheaper = make_scheme("same-time-cheaper", 400.0, 300)
        result = time_value_analysis(same_time_cheaper, self.baseline, 30)
        self.assertEqual(result["net_saving_cny"], 600.0)
        self.assertEqual(result["verdict"], "no_extra_time")
        self.assertIsNone(result["break_even_time_value_cny_per_hour"])

    def test_missing_price_is_unavailable(self) -> None:
        missing = make_scheme("missing", None, 300)
        result = time_value_analysis(missing, self.baseline, 30)
        self.assertIsNone(result["saving_cny"])
        self.assertIsNone(result["net_saving_cny"])
        self.assertEqual(result["verdict"], "unavailable")


if __name__ == "__main__":
    unittest.main()
