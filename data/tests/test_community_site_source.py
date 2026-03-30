import json
import logging
import os
import tempfile
import unittest
from unittest.mock import patch

from crawler.runtime import AppConfig
from crawler.sources.community_site_source import CommunitySourceSpec, run_community_source


class CommunitySiteSourceTests(unittest.TestCase):
    def test_post_mode_writes_rows_with_mocked_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "seed"), exist_ok=True)
            with open(os.path.join(td, "seed", "seed_places.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"name": "테스트", "district": "대전 서구", "road_address": "대전 서구 둔산로 1"}, ensure_ascii=False) + "\n")

            cfg = AppConfig(
                source="clien",
                part=5,
                mode="post",
                max_items=1,
                headful=False,
                sleep_base_ms=1,
                data_root=td,
                dt="20260303",
            )
            spec = CommunitySourceSpec(
                source="clien",
                domain="clien.net",
                source_search_url="https://www.clien.net/service/search?q={query}",
                allowed_modes={"post"},
            )

            logger = logging.getLogger("test.community_site_source")
            logger.handlers = []
            logger.addHandler(logging.NullHandler())

            with patch(
                "crawler.sources.community_site_source.discover_candidate_urls",
                return_value=(
                    ["https://www.clien.net/service/board/park/123"],
                    [{"route": "source_search", "status": "ok", "links": 1}],
                ),
            ), patch(
                "crawler.sources.community_site_source.fetch_html",
                return_value="<html></html>",
            ), patch(
                "crawler.sources.community_site_source._extract_post_bundle",
                return_value=("post title", "body content here", ["comment 1"]),
            ):
                run_community_source(part=5, mode="post", config=cfg, logger=logger, spec=spec)

            out = os.path.join(td, "raw", "clien", "part=5", "dt=20260303", "post.jsonl")
            self.assertTrue(os.path.exists(out))
            with open(out, "r", encoding="utf-8") as f:
                rows = [json.loads(x) for x in f if x.strip()]
            self.assertGreaterEqual(len(rows), 1)
            self.assertEqual(rows[0]["source"], "clien")
            self.assertIn("source_post_id", rows[0])


if __name__ == "__main__":
    unittest.main()
