from __future__ import annotations

from ..runtime import AppConfig
from .social_site_source import SocialSourceSpec, run_social_source

_SPEC = SocialSourceSpec(
    source="instagram",
    domain="instagram.com",
    source_search_url="https://www.instagram.com/explore/tags/{query}",
    allowed_modes={"video", "search_result", "post"},
    extra_domains=("www.instagram.com", "m.instagram.com"),
    extra_search_urls=(
        "https://www.instagram.com/explore/search/keyword/?q={query}",
        "https://www.instagram.com/explore/tags/{name}",
    ),
)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    run_social_source(part=part, mode=mode, config=config, logger=logger, spec=_SPEC)
