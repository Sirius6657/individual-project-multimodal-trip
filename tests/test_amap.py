import unittest

from core.amap import AmapClient, AmapError


class FakeAmapClient(AmapClient):
    def __init__(self, responses):
        super().__init__("test-key")
        self.responses = responses
        self.calls = []

    def _get(self, path, params):
        self.calls.append((path, params))
        value = self.responses.get(path)
        if isinstance(value, list):
            value = value.pop(0) if value else None
        if isinstance(value, Exception):
            raise value
        if value is None:
            raise AmapError(f"missing fake response: {path}")
        return value


def geocode(location, name="桃仙机场"):
    return {"status": "1", "geocodes": [{"location": location, "formatted_address": name}]}


class AmapClientTests(unittest.TestCase):
    def test_missing_key_raises(self):
        with self.assertRaises(AmapError):
            AmapClient("")

    def test_locate_uses_geocode_first(self):
        client = FakeAmapClient({"geocode/geo": geocode("123.45,41.67")})
        result = client.locate("桃仙机场", "沈阳")
        self.assertEqual(result["location"], "123.45,41.67")
        self.assertEqual(result["name"], "桃仙机场")
        self.assertEqual([call[0] for call in client.calls], ["geocode/geo"])

    def test_locate_falls_back_to_poi_search(self):
        client = FakeAmapClient(
            {
                "geocode/geo": {"status": "1", "geocodes": []},
                "place/text": {
                    "status": "1",
                    "pois": [{"location": "123.46,41.68", "name": "沈阳桃仙国际机场", "address": "机场路"}],
                },
            }
        )
        result = client.locate("桃仙机场", "沈阳")
        self.assertEqual(result["location"], "123.46,41.68")
        self.assertEqual([call[0] for call in client.calls], ["geocode/geo", "place/text"])

    def test_transfer_advice_uses_transit(self):
        client = FakeAmapClient(
            {
                "geocode/geo": [
                    geocode("123.45,41.67"),
                    geocode("123.55,41.77"),
                ],
                "direction/transit/integrated": {
                    "status": "1",
                    "route": {
                        "transits": [
                            {"duration": "3600", "distance": "12000"}
                        ]
                    },
                },
            }
        )
        # two locate calls share the fake geocode response
        advice = client.transfer_advice("桃仙机场", "沈阳站", "沈阳")
        self.assertTrue(advice["available"])
        self.assertFalse(advice["same_place"])
        self.assertEqual(advice["mode"], "transit")
        self.assertEqual(advice["duration_min"], 60)
        self.assertEqual(advice["distance_km"], 12.0)

    def test_transfer_advice_falls_back_to_driving(self):
        client = FakeAmapClient(
            {
                "geocode/geo": [
                    geocode("123.45,41.67"),
                    geocode("123.55,41.77"),
                ],
                "direction/transit/integrated": AmapError("公交路线不可用"),
                "direction/driving": {
                    "status": "1",
                    "route": {"paths": [{"duration": "1800", "distance": "15000"}]},
                },
            }
        )
        advice = client.transfer_advice("桃仙机场", "沈阳站", "沈阳")
        self.assertEqual(advice["mode"], "driving")
        self.assertEqual(advice["duration_min"], 30)
        self.assertEqual(advice["distance_km"], 15.0)

    def test_transfer_advice_marks_same_location(self):
        client = FakeAmapClient({"geocode/geo": geocode("123.45,41.67")})
        advice = client.transfer_advice("桃仙机场", "桃仙机场", "沈阳")
        self.assertTrue(advice["available"])
        self.assertTrue(advice["same_place"])
        self.assertEqual(advice["duration_min"], 0)


if __name__ == "__main__":
    unittest.main()
