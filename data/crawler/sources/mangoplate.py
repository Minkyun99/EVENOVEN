from __future__ import annotations

from ..runtime import AppConfig
from .content_site_source import ContentSourceSpec, run_content_site_source

_SPEC = ContentSourceSpec(
    source="mangoplate",
    domain="mangoplate.com",
    source_search_url="https://www.mangoplate.com/search/{query}",
    allowed_modes={"menu", "place", "review", "search_result"},
    extra_domains=("www.mangoplate.com",),
    extra_search_urls=(
        "https://www.mangoplate.com/search/{name}",
        "https://www.mangoplate.com/search/{district}%20{name}",
    ),
)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    run_content_site_source(part=part, mode=mode, config=config, logger=logger, spec=_SPEC)
