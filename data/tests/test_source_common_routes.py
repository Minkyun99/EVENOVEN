import unittest
from unittest.mock import patch

from crawler.sources import source_common


class SourceCommonRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        source_common._DISCOVERY_CACHE.clear()
        source_common._HTML_CACHE.clear()

    def test_build_query_variants_includes_bakery_hints(self) -> None:
        seed = {
            "name": "테스트하우스",
            "district": "대전 서구",
            "road_address": "대전 서구 둔산로 1",
            "category": "레스토랑",
        }
        variants = source_common.build_query_variants(seed, max_items=10)
        self.assertGreaterEqual(len(variants), 4)
        self.assertTrue(any("베이커리" in q or "빵집" in q for q in variants))

    def test_candidate_from_redirect_href(self) -> None:
        href = "https://www.google.com/url?sa=t&url=https%3A%2F%2Fwww.instagram.com%2Freel%2Fabc"
        candidate = source_common._candidate_from_href(href, domain="instagram.com")
        self.assertEqual(candidate, "https://www.instagram.com/reel/abc")

    def test_discover_candidate_urls_uses_multiple_routes(self) -> None:
        seed = {
            "name": "테스트빵집",
            "district": "대전 서구",
            "road_address": "대전 서구 둔산로 1",
            "url": "https://www.clien.net/service/board/park/1",
        }

        with patch("crawler.sources.source_common.fetch_html", return_value="<html></html>"), patch(
            "crawler.sources.source_common._extract_links",
            return_value=["https://www.clien.net/service/board/park/123"],
        ):
            candidates, routes = source_common.discover_candidate_urls(
                seed=seed,
                domain="clien.net",
                source_search_url="https://www.clien.net/service/search?q={query}",
                max_links=5,
                max_queries=1,
            )

        self.assertGreaterEqual(len(candidates), 2)
        route_names = {r.get("route") for r in routes}
        self.assertIn("source_search", route_names)
        self.assertIn("portal_naver", route_names)
        self.assertTrue(any(str(name).startswith("seed_url_") for name in route_names))

    def test_discover_candidate_urls_cache_reuses_previous_result(self) -> None:
        seed = {
            "name": "테스트빵집",
            "district": "대전 서구",
            "road_address": "대전 서구 둔산로 1",
        }

        with patch("crawler.sources.source_common.fetch_html", return_value="<html></html>") as mocked_fetch, patch(
            "crawler.sources.source_common._extract_links",
            return_value=["https://www.example.com/place/1"],
        ):
            source_common.discover_candidate_urls(
                seed=seed,
                domain="example.com",
                source_search_url="https://www.example.com/search?q={query}",
                max_links=5,
                max_queries=1,
            )
            source_common.discover_candidate_urls(
                seed=seed,
                domain="example.com",
                source_search_url="https://www.example.com/search?q={query}",
                max_links=5,
                max_queries=1,
            )

        self.assertEqual(mocked_fetch.call_count, 3)


if __name__ == "__main__":
    unittest.main()
