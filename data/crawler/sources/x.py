from __future__ import annotations

from ..runtime import AppConfig
from .social_site_source import SocialSourceSpec, run_social_source

_SPEC = SocialSourceSpec(
    source="x",
    domain="x.com",
    source_search_url="https://x.com/search?q={query}",
    allowed_modes={"video", "search_result", "post", "trend_series"},
    extra_domains=("www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"),
    extra_search_urls=(
        "https://twitter.com/search?q={query}",
        "https://x.com/search?q={name}",
    ),
)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    run_social_source(part=part, mode=mode, config=config, logger=logger, spec=_SPEC)
