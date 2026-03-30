import json
import logging
import os
import tempfile
import unittest
from unittest.mock import patch

from crawler.seed_updater import (
    PublicSeedUpdateConfig,
    _decode_csv_bytes,
    _extract_items_from_json,
    update_seed_from_public_data,
)


class SeedUpdaterTests(unittest.TestCase):
    def test_extract_items_from_json_prefers_data_list(self) -> None:
        payload = {
            "response": {
                "body": {
                    "items": {
                        "item": [{"name": "x"}],
                    }
                }
            },
            "data": [{"name": "a"}, {"name": "b"}],
        }
        rows = _extract_items_from_json(payload)
        self.assertEqual(len(rows), 2)

    def test_decode_csv_bytes_cp949(self) -> None:
        text = "사업장명,소재지도로명주소\n테스트베이커리,서울특별시 마포구 테스트로 1\n"
        blob = text.encode("cp949")
        decoded = _decode_csv_bytes(blob)
        self.assertIn("테스트베이커리", decoded)

    def test_decode_csv_bytes_utf8(self) -> None:
        text = "사업장명,소재지도로명주소\n고미당,서울특별시 종로구 종로 1\n"
        blob = text.encode("utf-8")
        decoded = _decode_csv_bytes(blob)
        self.assertIn("고미당", decoded)

    def test_update_seed_from_public_data_writes_seed_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            logger = logging.getLogger("test.seed_updater")
            logger.handlers = []
            logger.addHandler(logging.NullHandler())

            cfg = PublicSeedUpdateConfig(
                endpoint="https://example.com/openapi",
                api_key="dummy",
                data_root=td,
                output_path=os.path.join(td, "seed", "seed_places.jsonl"),
                part=-1,
                page_size=2,
                max_pages=3,
                timeout_sec=3,
            )

            page1 = [
                {
                    "BPLCNM": "테스트베이커리",
                    "RDNWHLADDR": "서울특별시 마포구 테스트로 1",
                    "SITEWHLADDR": "서울특별시 마포구 테스트동 1-1",
                    "X": "126.91",
                    "Y": "37.55",
                    "UPTAENM": "제과점",
                    "TRDSTATENM": "영업",
                },
                {
                    "BPLCNM": "폐업빵집",
                    "RDNWHLADDR": "서울특별시 마포구 테스트로 2",
                    "X": "126.92",
                    "Y": "37.56",
                    "UPTAENM": "제과점",
                    "TRDSTATENM": "폐업",
                },
            ]

            with patch("crawler.seed_updater._request_page", side_effect=[(page1, 2), ([], 2)]):
                stats = update_seed_from_public_data(config=cfg, logger=logger)

            self.assertEqual(stats["fetched_rows"], 2)
            self.assertEqual(stats["written_rows"], 1)
            self.assertTrue(os.path.exists(cfg.output_path))

            with open(cfg.output_path, "r", encoding="utf-8") as f:
                rows = [json.loads(x) for x in f if x.strip()]

            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["name"], "테스트베이커리")
            self.assertEqual(rows[0]["district"], "서울특별시 마포구")

    def test_update_seed_from_file_mode_without_api_key(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            logger = logging.getLogger("test.seed_updater.file")
            logger.handlers = []
            logger.addHandler(logging.NullHandler())

            cfg = PublicSeedUpdateConfig(
                endpoint="",
                api_key="",
                data_root=td,
                output_path=os.path.join(td, "seed", "seed_places.jsonl"),
                part=-1,
                source_kind="file",
                file_url="https://file.localdata.go.kr/file/bakeries/info",
            )

            rows = [
                {
                    "사업장명": "파일모드빵집",
                    "소재지도로명주소": "대전광역시 서구 둔산로 1",
                    "소재지지번주소": "대전광역시 서구 둔산동 1-1",
                    "위생업태명": "제과점",
                    "영업상태명": "영업",
                    "X": "127.38",
                    "Y": "36.35",
                }
            ]

            with patch("crawler.seed_updater._fetch_file_rows", return_value=rows):
                stats = update_seed_from_public_data(config=cfg, logger=logger)

            self.assertEqual(stats["source_kind"], "file")
            self.assertEqual(stats["written_rows"], 1)
            self.assertTrue(os.path.exists(cfg.output_path))

    def test_update_seed_from_public_data_applies_franchise_filter(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            logger = logging.getLogger("test.seed_updater.franchise")
            logger.handlers = []
            logger.addHandler(logging.NullHandler())

            cfg = PublicSeedUpdateConfig(
                endpoint="https://example.com/openapi",
                api_key="dummy",
                data_root=td,
                output_path=os.path.join(td, "seed", "seed_places.jsonl"),
                part=-1,
                page_size=10,
                max_pages=1,
                timeout_sec=3,
            )

            page1 = [
                {
                    "BPLCNM": "봉명파리바게뜨",
                    "RDNWHLADDR": "대전광역시 서구 둔산로 1",
                    "SITEWHLADDR": "대전광역시 서구 둔산동 1-1",
                    "UPTAENM": "제과점",
                    "TRDSTATENM": "영업",
                },
                {
                    "BPLCNM": "동네빵집",
                    "RDNWHLADDR": "대전광역시 서구 둔산로 2",
                    "SITEWHLADDR": "대전광역시 서구 둔산동 2-2",
                    "UPTAENM": "제과점",
                    "TRDSTATENM": "영업",
                },
            ]

            with patch.dict(
                os.environ,
                {
                    "FRANCHISE_FILTER_ENABLED": "1",
                    "FRANCHISE_BRANDS": "파리바게뜨",
                    "FRANCHISE_WHITELIST": "",
                    "FRANCHISE_BRANDS_PATH": os.path.join(td, "missing_brands.txt"),
                    "FRANCHISE_WHITELIST_PATH": os.path.join(td, "missing_whitelist.txt"),
                },
                clear=False,
            ):
                with patch("crawler.seed_updater._request_page", side_effect=[(page1, 2), ([], 2)]):
                    stats = update_seed_from_public_data(config=cfg, logger=logger)

            self.assertEqual(stats["fetched_rows"], 2)
            self.assertEqual(stats["written_rows"], 1)
            self.assertEqual(stats["skipped_franchise_rows"], 1)
            self.assertEqual(stats["skipped_duplicate_rows"], 0)

            with open(cfg.output_path, "r", encoding="utf-8") as f:
                rows = [json.loads(x) for x in f if x.strip()]

            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["name"], "동네빵집")

    def test_update_seed_dedups_same_store_across_floors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            logger = logging.getLogger("test.seed_updater.floor_dup")
            logger.handlers = []
            logger.addHandler(logging.NullHandler())

            cfg = PublicSeedUpdateConfig(
                endpoint="https://example.com/openapi",
                api_key="dummy",
                data_root=td,
                output_path=os.path.join(td, "seed", "seed_places.jsonl"),
                part=-1,
                page_size=10,
                max_pages=1,
                timeout_sec=3,
            )

            page1 = [
                {
                    "BPLCNM": "버터베이크",
                    "RDNWHLADDR": "대구광역시 수성구 달구벌대로 2480, 1층 101호 (범어동)",
                    "SITEWHLADDR": "대구광역시 수성구 범어동 197-6 1층 101호",
                    "UPTAENM": "제과점",
                    "TRDSTATENM": "영업",
                },
                {
                    "BPLCNM": "버터베이크",
                    "RDNWHLADDR": "대구광역시 수성구 달구벌대로 2480, 지하1층 B101호 (범어동)",
                    "SITEWHLADDR": "대구광역시 수성구 범어동 197-6 지하1층 B101호",
                    "UPTAENM": "제과점",
                    "TRDSTATENM": "영업",
                },
            ]

            with patch("crawler.seed_updater._request_page", side_effect=[(page1, 2), ([], 2)]):
                stats = update_seed_from_public_data(config=cfg, logger=logger)

            self.assertEqual(stats["fetched_rows"], 2)
            self.assertEqual(stats["written_rows"], 1)
            self.assertEqual(stats["skipped_duplicate_rows"], 1)


if __name__ == "__main__":
    unittest.main()



