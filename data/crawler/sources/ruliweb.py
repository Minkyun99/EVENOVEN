from __future__ import annotations

from ..runtime import AppConfig
from .community_site_source import CommunitySourceSpec, run_community_source

_SPEC = CommunitySourceSpec(
    source="ruliweb",
    domain="ruliweb.com",
    source_search_url="https://bbs.ruliweb.com/search?q={query}",
    allowed_modes={"search_result", "post", "comment"},
    extra_domains=("bbs.ruliweb.com", "m.ruliweb.com"),
    extra_search_urls=(
        "https://m.ruliweb.com/search?q={query}",
    ),
)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    run_community_source(part=part, mode=mode, config=config, logger=logger, spec=_SPEC)
