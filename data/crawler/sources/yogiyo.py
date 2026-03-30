from __future__ import annotations

from ..runtime import AppConfig
from .content_site_source import ContentSourceSpec, run_content_site_source

_SPEC = ContentSourceSpec(
    source="yogiyo",
    domain="yogiyo.co.kr",
    source_search_url="https://www.yogiyo.co.kr/mobile/#/search/{query}",
    allowed_modes={"menu", "place", "review", "search_result"},
    extra_domains=("www.yogiyo.co.kr", "m.yogiyo.co.kr"),
    extra_search_urls=(
        "https://www.yogiyo.co.kr/mobile/#/search/{name}",
        "https://www.yogiyo.co.kr/mobile/#/search/{district}%20{name}",
    ),
)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    run_content_site_source(part=part, mode=mode, config=config, logger=logger, spec=_SPEC)
