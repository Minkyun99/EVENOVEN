import json
import logging
import os
import tempfile
import unittest

from crawler.runtime import AppConfig
from crawler.sources.seed_route_source import SourceSpec, run_seed_route_source


class SeedRouteSourceTests(unittest.TestCase):
    def test_search_result_writes_output_and_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "seed"), exist_ok=True)
            seed_path = os.path.join(td, "seed", "seed_places.jsonl")
            with open(seed_path, "w", encoding="utf-8") as f:
                f.write(
                    json.dumps(
                        {
                            "name": "테스트베이커리",
                            "district": "대전 서구",
                            "road_address": "대전 서구 둔산로 1",
                            "lat": 36.35,
                            "lng": 127.38,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

            cfg = AppConfig(
                source="kakao_map",
                part=5,
                mode="search_result",
                max_items=1,
                headful=False,
                sleep_base_ms=1,
                data_root=td,
                dt="20260302",
            )

            spec = SourceSpec(
                source="kakao_map",
                domain="map.kakao.com",
                allowed_modes={"search_result"},
                source_search_url="https://map.kakao.com/?q={query}",
            )

            logger = logging.getLogger("test.seed_route_source")
            logger.handlers = []
            logger.addHandler(logging.NullHandler())

            run_seed_route_source(part=5, mode="search_result", config=cfg, logger=logger, spec=spec)

            out = os.path.join(td, "raw", "kakao_map", "part=5", "dt=20260302", "search_result.jsonl")
            self.assertTrue(os.path.exists(out))
            with open(out, "r", encoding="utf-8") as f:
                lines = [x for x in f if x.strip()]
            self.assertEqual(len(lines), 1)

            state = os.path.join(td, "state", "kakao_map_part5.json")
            with open(state, "r", encoding="utf-8") as f:
                state_obj = json.load(f)
            self.assertEqual(state_obj["seed_cursor"], 1)
            self.assertEqual(state_obj["mode"], "search_result")


if __name__ == "__main__":
    unittest.main()
