from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.loader import DEFAULT_ROUTE_DIR
from core.models import Segment
from core.online import (
    FlyAICliProvider,
    FlyAINodeProvider,
    ProviderResponse,
    QueryError,
    QueryService,
    QueryUnavailable,
    parse_flyai_payload,
)


def sample_payload() -> dict:
    return {
        "status": 0,
        "data": {
            "itemList": [
                {
                    "ticketPrice": 600,
                    "jumpUrl": "https://example.test/1",
                    "journeys": [
                        {
                            "journeyType": "直达",
                            "segments": [
                                {
                                    "depCityName": "沈阳",
                                    "depStationCode": "SHE",
                                    "arrCityName": "成都",
                                    "arrStationCode": "TFU",
                                    "depDateTime": "2027-02-10 08:00:00",
                                    "arrDateTime": "2027-02-10 11:00:00",
                                    "duration": 180,
                                    "marketingTransportName": "测试航司",
                                    "marketingTransportNo": "T1234",
                                    "seatClassName": "经济舱",
                                }
                            ],
                        }
                    ],
                },
                {
                    "ticketPrice": 500,
                    "journeys": [
                        {
                            "journeyType": "中转",
                            "segments": [
                                {"depDateTime": "2027-02-10 08:00:00"},
                                {"depDateTime": "2027-02-10 10:00:00"},
                            ],
                        }
                    ],
                },
                {
                    "ticketPrice": None,
                    "journeys": [
                        {
                            "journeyType": "直达",
                            "segments": [
                                {
                                    "depCityName": "沈阳",
                                    "depStationCode": "SHE",
                                    "arrCityName": "成都",
                                    "arrStationCode": "TFU",
                                    "depDateTime": "2027-02-10 12:00:00",
                                    "arrDateTime": "2027-02-10 15:00:00",
                                    "duration": 180,
                                    "marketingTransportName": "测试航司",
                                    "marketingTransportNo": "T5678",
                                }
                            ],
                        }
                    ],
                },
            ]
        },
    }


class FakeProvider:
    name = "fake"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str, str]] = []

    def available(self) -> bool:
        return True

    def fetch(self, kind, origin, destination, travel_date, *, label=""):
        self.calls.append((kind, origin, destination, travel_date))
        leg = Segment(
            segment_id=f"{kind}-{label}-{travel_date}",
            origin=origin,
            origin_code=origin[:3],
            origin_type="airport" if kind == "flight" else "station",
            destination=destination,
            destination_code=destination[:3],
            destination_type="airport" if kind == "flight" else "station",
            mode=kind,
            service_no=f"{label}-1",
            travel_date=travel_date,
            depart_time=datetime.fromisoformat(f"{travel_date} 08:00:00"),
            arrive_time=datetime.fromisoformat(f"{travel_date} 09:00:00"),
            duration_min=60,
            price_cny=100.0,
            source="fake",
            collected_at=datetime.fromisoformat("2026-12-28 12:00:00"),
        )
        return ProviderResponse(
            segments=(leg,),
            raw={"status": 0, "data": {"itemList": []}},
            source="fake",
            collected_at=datetime.fromisoformat("2026-12-28 12:00:00"),
        )


class OnlineTests(unittest.TestCase):
    def test_parse_keeps_direct_and_missing_price(self) -> None:
        segments = parse_flyai_payload(
            sample_payload(),
            "flight",
            "2027-02-10",
            label="SHE_CTU",
        )
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0].price_cny, 600.0)
        self.assertEqual(segments[0].service_no, "T1234")
        self.assertIsNone(segments[1].price_cny)
        self.assertEqual(segments[0].travel_date, "2027-02-10")

    def test_static_snapshot_precedes_provider(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            provider = FakeProvider()
            service = QueryService(DEFAULT_ROUTE_DIR, Path(tmp), provider=provider)
            outcome = service.get_segments("2027-01-01")
            self.assertEqual(outcome.source_kind, "static")
            self.assertEqual(provider.calls, [])
            self.assertGreater(len(outcome.segments), 0)

    def test_online_query_caches_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            provider = FakeProvider()
            service = QueryService(DEFAULT_ROUTE_DIR, Path(tmp), provider=provider)
            first = service.get_segments("2027-02-10")
            self.assertEqual(first.source_kind, "online")
            self.assertEqual(len(provider.calls), 12)
            self.assertEqual(len(first.segments), 12)
            self.assertTrue((Path(tmp) / "shenyang_chengdu" / "2027-02-10" / "segments.csv").exists())
            manifest = json.loads(
                (Path(tmp) / "shenyang_chengdu" / "2027-02-10" / "collection_manifest.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(len(manifest["queries"]), 12)

            second = service.get_segments("2027-02-10")
            self.assertEqual(second.source_kind, "cache")
            self.assertEqual(len(provider.calls), 12)
            self.assertEqual(len(second.segments), 12)

    def test_unavailable_provider_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            service = QueryService(DEFAULT_ROUTE_DIR, Path(tmp), provider=None)
            with self.assertRaises(QueryUnavailable):
                service.get_segments("2027-02-10")

    def test_cli_provider_availability_checks_paths(self) -> None:
        provider = FlyAICliProvider(run_sh="Z:/missing/run.sh", bash_exe="Z:/missing/bash.exe")
        self.assertFalse(provider.available())

    def test_node_provider_requires_key_and_executable(self) -> None:
        without_key = FlyAINodeProvider(
            api_key="",
            npx_exe=sys.executable,
            flyai_exe="",
        )
        self.assertFalse(without_key.available())
        with_key = FlyAINodeProvider(
            api_key="test-key",
            npx_exe=sys.executable,
            flyai_exe="",
        )
        self.assertTrue(with_key.available())

    def test_node_provider_uses_environment_key_and_parses_response(self) -> None:
        completed = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=json.dumps(sample_payload(), ensure_ascii=False),
            stderr="",
        )
        provider = FlyAINodeProvider(
            api_key="test-secret-key",
            npx_exe=sys.executable,
            flyai_exe="",
        )
        with patch("core.online.subprocess.run", return_value=completed) as run:
            response = provider.fetch(
                "flight",
                "沈阳",
                "成都",
                "2027-02-10",
                label="SHE_CTU",
            )
        command = run.call_args.args[0]
        self.assertIn("--yes", command)
        self.assertIn(FlyAINodeProvider.default_package, command)
        self.assertIn("search-flight", command)
        self.assertEqual(run.call_args.kwargs["env"]["FLYAI_API_KEY"], "test-secret-key")
        self.assertNotIn("test-secret-key", " ".join(command))
        self.assertEqual(len(response.segments), 2)
        self.assertEqual(response.segments[0].price_cny, 600.0)

    def test_node_provider_reports_missing_key(self) -> None:
        provider = FlyAINodeProvider(
            api_key="",
            npx_exe=sys.executable,
            flyai_exe="",
        )
        with self.assertRaises(QueryError):
            provider.fetch("flight", "沈阳", "成都", "2027-02-10")


if __name__ == "__main__":
    unittest.main()
