from __future__ import annotations

from ..runtime import AppConfig
from .social_site_source import SocialSourceSpec, run_social_source

_SPEC = SocialSourceSpec(
    source="tiktok",
    domain="tiktok.com",
    source_search_url="https://www.tiktok.com/search?q={query}",
    allowed_modes={"video", "search_result", "trend_series"},
    extra_domains=("www.tiktok.com", "m.tiktok.com"),
    extra_search_urls=(
        "https://www.tiktok.com/tag/{query}",
        "https://www.tiktok.com/search?q={name}",
    ),
)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    run_social_source(part=part, mode=mode, config=config, logger=logger, spec=_SPEC)
