from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.generator import (
    build_schemes,
    generate_candidate_schemes,
    required_transfer_minutes,
    transfer_wait_minutes,
)
from core.models import Segment


def segment(
    segment_id: str,
    origin: str,
    origin_code: str,
    destination: str,
    destination_code: str,
    mode: str,
    depart: str,
    arrive: str,
    price: float,
    duration: int,
) -> Segment:
    return Segment(
        segment_id=segment_id,
        origin=origin,
        origin_code=origin_code,
        origin_type="airport" if mode == "flight" else "station",
        destination=destination,
        destination_code=destination_code,
        destination_type="airport" if mode == "flight" else "station",
        mode=mode,
        travel_date="2027-01-10",
        depart_time=datetime.fromisoformat(depart),
        arrive_time=datetime.fromisoformat(arrive),
        duration_min=duration,
        price_cny=price,
    )


class GeneratorTests(unittest.TestCase):
    def test_transfer_buffers(self) -> None:
        first = segment(
            "A", "沈阳", "SHE", "北京", "PKX", "flight",
            "2027-01-10 08:00", "2027-01-10 09:00", 400, 60,
        )
        same_airport = segment(
            "B", "北京", "PKX", "成都", "TFU", "flight",
            "2027-01-10 10:30", "2027-01-10 12:30", 380, 120,
        )
        other_airport = segment(
            "C", "北京", "PEK", "成都", "TFU", "flight",
            "2027-01-10 11:30", "2027-01-10 13:30", 380, 120,
        )
        self.assertEqual(required_transfer_minutes(first, same_airport), 90)
        self.assertEqual(required_transfer_minutes(first, other_airport), 180)
        self.assertEqual(transfer_wait_minutes(first, same_airport), 90)
        self.assertEqual(transfer_wait_minutes(first, other_airport), 150)

    def test_generates_direct_and_feasible_transfer(self) -> None:
        direct = segment(
            "D", "沈阳", "SHE", "成都", "TFU", "flight",
            "2027-01-10 08:00", "2027-01-10 10:00", 600, 120,
        )
        first = segment(
            "A", "沈阳", "SHE", "北京", "PKX", "flight",
            "2027-01-10 08:00", "2027-01-10 09:00", 400, 60,
        )
        next_good = segment(
            "B", "北京", "PKX", "成都", "TFU", "flight",
            "2027-01-10 10:30", "2027-01-10 12:30", 380, 120,
        )
        next_too_early = segment(
            "C", "北京", "PKX", "成都", "TFU", "flight",
            "2027-01-10 10:00", "2027-01-10 12:00", 380, 120,
        )
        candidates = generate_candidate_schemes(
            [direct, first, next_good, next_too_early],
            ["北京"],
            2,
            origin_city="沈阳",
            destination_city="成都",
        )
        keys = {tuple(leg.segment_id for leg in legs) for legs in candidates}
        self.assertIn(("D",), keys)
        self.assertIn(("A", "B"), keys)
        self.assertNotIn(("A", "C"), keys)

    def test_build_schemes_sets_wait_as_transfer_buffer(self) -> None:
        first = segment(
            "A", "沈阳", "SHE", "北京", "PKX", "flight",
            "2027-01-10 08:00", "2027-01-10 09:00", 400, 60,
        )
        second = segment(
            "B", "北京", "PKX", "成都", "TFU", "flight",
            "2027-01-10 10:30", "2027-01-10 12:30", 380, 120,
        )
        route = {
            "origin": {"city": "沈阳"},
            "destination": {"city": "成都"},
            "hubs": [{"city": "北京"}],
            "max_legs": 2,
        }
        schemes = build_schemes(route, [first, second])
        self.assertEqual(len(schemes), 1)
        self.assertEqual(schemes[0].transfer_buffer_min, 90)
        self.assertEqual(schemes[0].total_price_cny, 780)
        self.assertEqual(schemes[0].total_duration_min, 270)


if __name__ == "__main__":
    unittest.main()
