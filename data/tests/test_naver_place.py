import unittest
from unittest.mock import patch

from crawler.sources.naver_place import (
    BlockedBySourceError,
    _extract_place_id_from_text,
    _goto_checked,
    _is_blocked_html,
    _is_blocked_text,
    _remaining_block_seconds,
)


class _DummyResponse:
    def __init__(self, status: int):
        self.status = status


class _DummyPage:
    def __init__(self, status: int = 200, url: str = "https://m.place.naver.com", html: str = "<html></html>", title: str = "ok"):
        self._resp = _DummyResponse(status)
        self.url = url
        self._html = html
        self._title = title

    def goto(self, *_args, **_kwargs):
        return self._resp

    def content(self):
        return self._html

    def title(self):
        return self._title


class NaverPlaceIdTests(unittest.TestCase):
    def test_extract_place_id_entry_url(self) -> None:
        text = "https://map.naver.com/p/entry/place/1831290419?c=127.45,36.32"
        self.assertEqual(_extract_place_id_from_text(text), "1831290419")

    def test_extract_place_id_place_url(self) -> None:
        text = "https://m.place.naver.com/place/123456789/home"
        self.assertEqual(_extract_place_id_from_text(text), "123456789")

    def test_extract_place_id_ignores_too_short_number(self) -> None:
        text = "https://m.place.naver.com/place/1/home"
        self.assertIsNone(_extract_place_id_from_text(text))


class NaverPlaceBlockGuardTests(unittest.TestCase):
    def test_is_blocked_text_detects_common_patterns(self) -> None:
        self.assertFalse(_is_blocked_text("captcha"))
        self.assertTrue(_is_blocked_text("\ube44\uc815\uc0c1\uc801\uc778 \uc811\uadfc"))
        self.assertFalse(_is_blocked_text("normal place page"))

    def test_is_blocked_html_detects_hard_block_phrases(self) -> None:
        self.assertTrue(_is_blocked_html("HTTP Status 429"))
        self.assertFalse(_is_blocked_html("<script src='ncaptcha-api.js'></script>"))

    def test_goto_checked_raises_on_status_429(self) -> None:
        page = _DummyPage(status=429)
        with self.assertRaises(BlockedBySourceError):
            _goto_checked(page, "https://m.place.naver.com/place/123456789/home")

    def test_goto_checked_raises_on_blocked_title(self) -> None:
        page = _DummyPage(status=200, title="\uc790\ub3d9\uc785\ub825 \ubc29\uc9c0")
        with self.assertRaises(BlockedBySourceError):
            _goto_checked(page, "https://m.place.naver.com/place/123456789/home")

    def test_goto_checked_allows_ncaptcha_script_without_block_phrase(self) -> None:
        html = "<html><head><script src='https://ncpt.naver.com/static/ncaptcha-api.js'></script></head><body>ok</body></html>"
        page = _DummyPage(status=200, html=html, title="\ub124\uc774\ubc84 \ud50c\ub808\uc774\uc2a4")
        self.assertIsInstance(_goto_checked(page, "https://m.place.naver.com/place/123456789/home"), str)


class NaverPlaceCooldownStateTests(unittest.TestCase):
    def test_remaining_block_seconds(self) -> None:
        with patch("crawler.sources.naver_place.time.time", return_value=1000):
            self.assertEqual(_remaining_block_seconds({"naver_blocked_until_epoch": 1120}), 120)
            self.assertEqual(_remaining_block_seconds({"naver_blocked_until_epoch": 900}), 0)
            self.assertEqual(_remaining_block_seconds({}), 0)


if __name__ == "__main__":
    unittest.main()
