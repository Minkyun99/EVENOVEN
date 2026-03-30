import unittest

from crawler.runtime import in_part, resolve_part


class PartitionAssignmentTests(unittest.TestCase):
    def test_known_region_assignment(self) -> None:
        self.assertEqual(resolve_part({"district": "서울특별시 종로구", "road_address": "서울특별시 종로구"}), 0)
        self.assertEqual(resolve_part({"district": "경기도 수원시", "road_address": "경기도 수원시"}), 1)
        self.assertEqual(resolve_part({"district": "부산광역시 해운대구", "road_address": "부산광역시 해운대구"}), 2)
        self.assertEqual(resolve_part({"district": "대구광역시 중구", "road_address": "대구광역시 중구"}), 3)
        self.assertEqual(resolve_part({"district": "전라남도 목포시", "road_address": "전라남도 목포시"}), 4)
        self.assertEqual(resolve_part({"district": "충청북도 청주시", "road_address": "충청북도 청주시"}), 5)

    def test_fallback_assignment_is_deterministic(self) -> None:
        seed = {
            "name": "mystery bakery",
            "district": "",
            "road_address": "unknown road",
            "jibun_address": "",
        }
        p1 = resolve_part(seed)
        p2 = resolve_part(seed)
        self.assertEqual(p1, p2)
        self.assertTrue(0 <= p1 <= 5)

    def test_in_part_is_single_partition(self) -> None:
        seed = {"district": "서울특별시 중구", "road_address": "서울특별시 중구"}
        matches = [part for part in range(6) if in_part(seed, part)]
        self.assertEqual(matches, [0])


if __name__ == "__main__":
    unittest.main()
