import json
import logging
import os
import tempfile
import unittest
from unittest.mock import patch

from crawler.runtime import AppConfig
from crawler.sources import dcinside


class DcinsideSourceTests(unittest.TestCase):
    def test_resolve_post_url_handles_javascript_links(self) -> None:
        self.assertEqual(
            dcinside._resolve_post_url("javascript:;", "123"),
            "https://gall.dcinside.com/board/view/?id=food&no=123",
        )
        self.assertEqual(
            dcinside._resolve_post_url("/board/view/?id=food&no=456", "456"),
            "https://gall.dcinside.com/board/view/?id=food&no=456",
        )
        self.assertIsNone(dcinside._resolve_post_url("javascript:;", "abc"))

    def test_run_writes_fallback_post_when_no_posts_collected(self) -> None:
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
                source="dcinside",
                part=5,
                mode="post",
                max_items=1,
                headful=False,
                sleep_base_ms=1,
                data_root=td,
                dt="20260303",
            )

            logger = logging.getLogger("test.dcinside")
            logger.handlers = []
            logger.addHandler(logging.NullHandler())

            with patch("crawler.sources.dcinside._collect_board_posts", return_value=[]):
                dcinside.run(part=5, mode="post", config=cfg, logger=logger)

            out = os.path.join(td, "raw", "dcinside", "part=5", "dt=20260303", "post.jsonl")
            self.assertTrue(os.path.exists(out))
            with open(out, "r", encoding="utf-8") as f:
                rows = [json.loads(x) for x in f if x.strip()]

            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["source"], "dcinside")
            self.assertEqual(rows[0]["raw"]["kind"], "fallback")


if __name__ == "__main__":
    unittest.main()
