import json
import os
import tempfile
import unittest
from unittest.mock import patch

from crawler.runtime import load_seed_jsonl


class RuntimeSeedLoadTests(unittest.TestCase):
    def test_load_seed_jsonl_filters_franchise(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            seed_dir = os.path.join(td, "seed")
            os.makedirs(seed_dir, exist_ok=True)
            seed_path = os.path.join(seed_dir, "seed_places.jsonl")

            rows = [
                {
                    "name": "파리바게뜨 청주IP",
                    "district": "대전 서구",
                    "road_address": "대전 서구 둔산로 1",
                },
                {
                    "name": "블랑제리용산점",
                    "district": "서울 용산구",
                    "road_address": "서울특별시 용산구 한강대로23길 55, 지하2층 (한강로3가, 이마트)",
                },
                {
                    "name": "피자스쿨총신대점",
                    "district": "서울 동작구",
                    "road_address": "서울특별시 동작구 동작대로27길 28",
                },
                {
                    "name": "동네빵집",
                    "district": "대전 서구",
                    "road_address": "대전 서구 둔산로 2",
                },
            ]
            with open(seed_path, "w", encoding="utf-8") as f:
                for row in rows:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")

            with patch.dict(
                os.environ,
                {
                    "FRANCHISE_FILTER_ENABLED": "1",
                    "FRANCHISE_BRANDS": "파리바게뜨",
                    "ENTERPRISE_EXCLUDE_KEYWORDS": "이마트,홈플러스,풀무원",
                    "NON_BAKERY_EXCLUDE_KEYWORDS": "피자,pizza",
                    "FRANCHISE_WHITELIST": "",
                    "FRANCHISE_BRANDS_PATH": os.path.join(td, "missing_brands.txt"),
                    "FRANCHISE_WHITELIST_PATH": os.path.join(td, "missing_whitelist.txt"),
                },
                clear=False,
            ):
                loaded = load_seed_jsonl(seed_path)

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["name"], "동네빵집")


if __name__ == "__main__":
    unittest.main()
