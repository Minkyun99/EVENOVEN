import unittest

from crawler.schema_normalize import normalize_lat_lng, normalize_place


class SchemaNormalizeTests(unittest.TestCase):
    def test_normalize_lat_lng(self) -> None:
        row = {"latitude": "37.5001", "longitude": "127.1002"}
        out = normalize_lat_lng(row)
        self.assertEqual(out["lat"], 37.5001)
        self.assertEqual(out["lng"], 127.1002)

    def test_normalize_place_shape(self) -> None:
        out = normalize_place({"name": "A", "district": "Seoul", "lat": "37.1", "lng": "127.2"})
        self.assertEqual(out["name"], "A")
        self.assertEqual(out["district"], "Seoul")
        self.assertEqual(out["lat"], 37.1)
        self.assertEqual(out["lng"], 127.2)
        self.assertIn("waiting", out)
        self.assertIn("keyword", out)


if __name__ == "__main__":
    unittest.main()
