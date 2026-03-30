import json
import logging
import os
import tempfile
import unittest
from unittest.mock import patch

from crawler.runtime import AppConfig
from crawler.sources.content_site_source import ContentSourceSpec, run_content_site_source


class ContentSiteSourceTests(unittest.TestCase):
    def test_search_result_writes_with_mocked_routes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "seed"), exist_ok=True)
            with open(os.path.join(td, "seed", "seed_places.jsonl"), "w", encoding="utf-8") as f:
                f.write(
                    json.dumps(
                        {
                            "name": "테스트빵집",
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
                source="mangoplate",
                part=5,
                mode="search_result",
                max_items=1,
                headful=False,
                sleep_base_ms=1,
                data_root=td,
                dt="20260303",
            )
            spec = ContentSourceSpec(
                source="mangoplate",
                domain="mangoplate.com",
                source_search_url="https://www.mangoplate.com/search/{query}",
                allowed_modes={"search_result"},
            )

            logger = logging.getLogger("test.content_site_source")
            logger.handlers = []
            logger.addHandler(logging.NullHandler())

            with patch(
                "crawler.sources.content_site_source.discover_candidate_urls",
                return_value=(
                    ["https://www.mangoplate.com/restaurants/abc"],
                    [{"route": "source_search", "status": "ok", "links": 1}],
                ),
            ):
                run_content_site_source(part=5, mode="search_result", config=cfg, logger=logger, spec=spec)

            out = os.path.join(td, "raw", "mangoplate", "part=5", "dt=20260303", "search_result.jsonl")
            self.assertTrue(os.path.exists(out))
            with open(out, "r", encoding="utf-8") as f:
                rows = [json.loads(x) for x in f if x.strip()]

            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["source"], "mangoplate")
            self.assertEqual(len(rows[0]["candidate_urls"]), 1)


if __name__ == "__main__":
    unittest.main()
