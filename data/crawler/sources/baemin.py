from __future__ import annotations

from ..runtime import AppConfig
from .content_site_source import ContentSourceSpec, run_content_site_source

_SPEC = ContentSourceSpec(
    source="baemin",
    domain="baemin.com",
    source_search_url="https://www.baemin.com/search?keyword={query}",
    allowed_modes={"menu", "place", "review", "search_result"},
    extra_domains=("www.baemin.com", "m.baemin.com", "baemin.me"),
    extra_search_urls=(
        "https://www.baemin.com/search?keyword={name}",
        "https://www.baemin.com/search?keyword={district}%20{name}",
    ),
)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    run_content_site_source(part=part, mode=mode, config=config, logger=logger, spec=_SPEC)
