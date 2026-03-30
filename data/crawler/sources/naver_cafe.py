from __future__ import annotations

from ..runtime import AppConfig
from .community_site_source import CommunitySourceSpec, run_community_source

_SPEC = CommunitySourceSpec(
    source="naver_cafe",
    domain="cafe.naver.com",
    source_search_url="https://search.naver.com/search.naver?query=site:cafe.naver.com+{query}",
    allowed_modes={"search_result", "post", "comment"},
    extra_domains=("m.cafe.naver.com",),
    extra_search_urls=(
        "https://search.naver.com/search.naver?where=article&query=site:cafe.naver.com+{query}",
    ),
)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    run_community_source(part=part, mode=mode, config=config, logger=logger, spec=_SPEC)
