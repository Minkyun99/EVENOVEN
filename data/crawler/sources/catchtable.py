from __future__ import annotations

from ..runtime import AppConfig
from .content_site_source import ContentSourceSpec, run_content_site_source

_SPEC = ContentSourceSpec(
    source="catchtable",
    domain="catchtable.net",
    source_search_url="https://www.catchtable.net/shop/search?keyword={query}",
    allowed_modes={"place", "search_result", "waiting_snapshot"},
    extra_domains=("www.catchtable.net", "www.catchtable.co.kr", "app.catchtable.co.kr"),
    extra_search_urls=(
        "https://www.catchtable.net/shop/search?keyword={name}",
        "https://www.catchtable.net/shop/search?keyword={district}%20{name}",
    ),
)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    run_content_site_source(part=part, mode=mode, config=config, logger=logger, spec=_SPEC)
