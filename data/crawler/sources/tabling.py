from __future__ import annotations

from ..runtime import AppConfig
from .content_site_source import ContentSourceSpec, run_content_site_source

_SPEC = ContentSourceSpec(
    source="tabling",
    domain="tabling.co.kr",
    source_search_url="https://www.tabling.co.kr/search?keyword={query}",
    allowed_modes={"place", "search_result", "waiting_snapshot"},
    extra_domains=("www.tabling.co.kr", "m.tabling.co.kr"),
    extra_search_urls=(
        "https://www.tabling.co.kr/search?keyword={name}",
        "https://www.tabling.co.kr/search?keyword={district}%20{name}",
    ),
)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    run_content_site_source(part=part, mode=mode, config=config, logger=logger, spec=_SPEC)
