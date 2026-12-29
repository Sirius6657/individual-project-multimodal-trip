from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.formatting import build_12306_url, format_duration, scheme_query_links
from core.models import Scheme, Segment
from core.online import parse_flyai_payload


class FormattingTests(unittest.TestCase):
    def test_duration_uses_hours_and_minutes(self) -> None:
        self.assertEqual(format_duration(130), "2小时10分钟")
        self.assertEqual(format_duration(120), "2小时")
        self.assertEqual(format_duration(45), "45分钟")
        self.assertEqual(format_duration(None), "时间未知")

    def test_12306_url_contains_route_and_date(self) -> None:
        leg = Segment(
            segment_id="T1",
            origin="沈阳",
            origin_code="SHE",
            origin_type="station",
            origin_name="沈阳站",
            destination="成都",
            destination_code="ICW",
            destination_type="station",
            destination_name="成都东站",
            mode="train",
            service_no="G128",
            travel_date="2027-01-10",
        )
        url = build_12306_url(leg)
        self.assertTrue(url.startswith("https://kyfw.12306.cn/otn/leftTicket/init?"))
        query = parse_qs(urlparse(url).query)
        self.assertEqual(query["fs"], ["沈阳"])
        self.assertEqual(query["ts"], ["成都东"])
        self.assertEqual(query["date"], ["2027-01-10"])

    def test_scheme_links_mark_flight_as_pending(self) -> None:
        train = Segment(
            segment_id="T1",
            origin="沈阳",
            origin_code="SHE",
            origin_type="station",
            origin_name="沈阳站",
            destination="北京",
            destination_code="BJP",
            destination_type="station",
            destination_name="北京站",
            mode="train",
            service_no="G128",
            travel_date="2027-01-10",
        )
        flight = Segment(
            segment_id="F1",
            origin="北京",
            origin_code="PEK",
            origin_type="airport",
            origin_name="首都机场",
            destination="成都",
            destination_code="TFU",
            destination_type="airport",
            destination_name="天府机场",
            mode="flight",
            service_no="CA123",
            source_url="https://example.com/flight",
            depart_time=datetime.fromisoformat("2027-01-10 12:00:00"),
            travel_date="2027-01-10",
        )
        links = scheme_query_links(Scheme("S1", (train, flight)))
        self.assertEqual([kind for kind, _, _ in links], ["rail", "flight"])
        self.assertIn("12306", links[0][1])
        self.assertEqual(links[1][2], "https://example.com/flight")
        self.assertNotIn("待商讨", links[1][1])

    def test_train_transfer_is_kept_as_one_rail_job(self) -> None:
        payload = {
            "data": {
                "itemList": [
                    {
                        "journeys": [
                            {
                                "journeyType": "中转",
                                "segments": [
                                    {
                                        "depCityName": "沈阳",
                                        "arrCityName": "北京",
                                        "depStationCode": "SYT",
                                        "arrStationCode": "IFP",
                                        "depStationName": "沈阳站",
                                        "arrStationName": "北京朝阳站",
                                        "depDateTime": "2027-01-01 01:53:00",
                                        "arrDateTime": "2027-01-01 04:42:00",
                                        "duration": "169",
                                        "marketingTransportName": "特",
                                        "marketingTransportNo": "T4120",
                                        "seatClassName": "二等座",
                                    },
                                    {
                                        "depCityName": "北京",
                                        "arrCityName": "北京",
                                        "depStationCode": "YUP",
                                        "arrStationCode": "VNP",
                                        "depStationName": "亦庄站",
                                        "arrStationName": "北京南站",
                                        "depDateTime": "2027-01-01 06:49:00",
                                        "arrDateTime": "2027-01-01 07:00:00",
                                        "duration": "11",
                                        "marketingTransportName": "高铁",
                                        "marketingTransportNo": "G6608",
                                        "seatClassName": "二等座",
                                    },
                                ],
                                "totalDuration": "307",
                            }
                        ],
                        "price": "267.50",
                        "jumpUrl": "https://example.com/rail",
                    }
                ]
            }
        }
        segments = parse_flyai_payload(payload, "train", "2027-01-01", label="SY_BJ")
        self.assertEqual(len(segments), 1)
        segment = segments[0]
        self.assertEqual(segment.journey_type, "中转")
        self.assertEqual(segment.service_no, "T4120 + G6608")
        self.assertEqual(segment.duration_min, 307)
        self.assertEqual(segment.price_cny, 267.5)
        self.assertIn("内部换乘", segment.notes)
        self.assertIn("G6608", segment.notes)


if __name__ == "__main__":
    unittest.main()
