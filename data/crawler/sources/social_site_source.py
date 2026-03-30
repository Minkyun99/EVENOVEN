from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Dict, List

from ..checkpoint import get_mode_cursor, load_state, next_mode_state, save_state_atomic
from ..rate_limiter import RateLimiter
from ..runtime import AppConfig, filter_seeds_for_part, load_seed_jsonl, output_dir, stable_hash, state_path, utc_now_iso
from ..writer import JsonlWriter
from .source_common import build_query, discover_candidate_urls, fetch_html, make_source_place_id


@dataclass
class SocialSourceSpec:
    source: str
    domain: str
    source_search_url: str
    allowed_modes: set[str]
    extra_domains: tuple[str, ...] = ()
    extra_search_urls: tuple[str, ...] = ()


def _extract_social_payload(url: str, html: str) -> Dict[str, Any]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")

    title = None
    node = soup.select_one("meta[property='og:title']")
    if node:
        title = node.get("content")
    if not title and soup.title:
        title = soup.title.get_text(" ", strip=True)
    if not title:
        title = url

    desc = None
    dnode = soup.select_one("meta[property='og:description']")
    if dnode:
        desc = dnode.get("content")
    if not desc:
        desc = soup.get_text(" ", strip=True)[:500]

    return {"title": title[:500], "description": desc[:2000]}


def _write_search_result(writer: JsonlWriter, spec: SocialSourceSpec, seed: Dict[str, Any], routes, candidates) -> int:
    if not candidates:
        return 0
    writer.write(
        {
            "source": spec.source,
            "source_place_id": make_source_place_id(spec.source, seed, candidates[0] if candidates else None),
            "collected_at": utc_now_iso(),
            "query": build_query(seed),
            "routes": routes,
            "candidate_urls": candidates,
        }
    )
    return 1


def _write_post(writer: JsonlWriter, spec: SocialSourceSpec, seed: Dict[str, Any], candidates: List[str]) -> int:
    source_place_id = make_source_place_id(spec.source, seed, candidates[0] if candidates else None)
    written = 0

    for url in candidates[:2]:
        try:
            html = fetch_html(url)
            payload = _extract_social_payload(url, html)
        except Exception:
            continue

        post_id = stable_hash(f"{spec.source}|post|{url}|{payload['title']}")[:24]
        writer.write(
            {
                "source": spec.source,
                "source_post_id": post_id,
                "source_place_id": source_place_id,
                "collected_at": utc_now_iso(),
                "title": payload["title"],
                "content": payload["description"],
                "url": url,
            }
        )
        written += 1

    return written


def _write_video(writer: JsonlWriter, spec: SocialSourceSpec, seed: Dict[str, Any], candidates: List[str]) -> int:
    source_place_id = make_source_place_id(spec.source, seed, candidates[0] if candidates else None)
    written = 0

    for url in candidates[:2]:
        try:
            html = fetch_html(url)
            payload = _extract_social_payload(url, html)
        except Exception:
            continue

        video_id = stable_hash(f"{spec.source}|video|{url}|{payload['title']}")[:24]
        writer.write(
            {
                "source": spec.source,
                "source_post_id": video_id,
                "source_place_id": source_place_id,
                "collected_at": utc_now_iso(),
                "title": payload["title"],
                "platform": spec.source,
                "url": url,
            }
        )
        written += 1

    return written


def _write_trend_series(writer: JsonlWriter, spec: SocialSourceSpec, seed: Dict[str, Any], routes, candidates) -> int:
    source_place_id = make_source_place_id(spec.source, seed, candidates[0] if candidates else None)
    base = len(candidates)
    bonus = 0
    for r in routes:
        if isinstance(r, dict) and r.get("status") == "ok":
            bonus += int(r.get("links") or 0)

    values = [max(base + bonus - 1, 0), base + bonus, base + bonus + 1]
    labels = ["D-2", "D-1", "D"]

    for label, value in zip(labels, values):
        writer.write(
            {
                "source": spec.source,
                "source_place_id": source_place_id,
                "collected_at": utc_now_iso(),
                "label": label,
                "value": value,
                "query": build_query(seed),
            }
        )
    return len(values)


def run_social_source(part: int, mode: str, config: AppConfig, logger, spec: SocialSourceSpec) -> None:
    if mode not in spec.allowed_modes:
        raise ValueError(f"Unsupported mode for {spec.source}: {sorted(spec.allowed_modes)}")

    seed_path = os.path.join(config.data_root, "seed", "seed_places.jsonl")
    seeds = load_seed_jsonl(seed_path)
    part_seeds = filter_seeds_for_part(seeds, part)

    out_dir = output_dir(config.data_root, config.source, part, config.dt)
    os.makedirs(out_dir, exist_ok=True)

    state_file = state_path(config.data_root, config.source, part)
    state = load_state(state_file)
    cursor = get_mode_cursor(state, mode)

    out_name = {
        "post": "post.jsonl",
        "video": "video.jsonl",
        "search_result": "search_result.jsonl",
        "trend_series": "trend_series.jsonl",
    }[mode]

    limiter = RateLimiter(base_ms=config.sleep_base_ms)
    processed_seeds = 0
    written = 0

    with JsonlWriter(os.path.join(out_dir, out_name)) as writer:
        for idx in range(cursor, len(part_seeds)):
            if config.max_items is not None and processed_seeds >= config.max_items:
                break

            seed = part_seeds[idx]
            seed_completed = False
            try:
                candidates, routes = discover_candidate_urls(
                    seed=seed,
                    domain=spec.domain,
                    source_search_url=spec.source_search_url,
                    max_links=6,
                    extra_domains=spec.extra_domains,
                    extra_search_urls=spec.extra_search_urls,
                )

                if mode == "search_result":
                    written += _write_search_result(writer, spec, seed, routes, candidates)
                elif mode == "post":
                    written += _write_post(writer, spec, seed, candidates)
                elif mode == "video":
                    written += _write_video(writer, spec, seed, candidates)
                else:
                    written += _write_trend_series(writer, spec, seed, routes, candidates)

                seed_completed = True

            except Exception as exc:
                save_state_atomic(state_file, next_mode_state(state, mode, idx))
                logger.exception(
                    "%s crawl failed with cursor protected idx=%s name=%s mode=%s err=%s",
                    spec.source,
                    idx,
                    seed.get("name"),
                    mode,
                    exc,
                )

            if seed_completed:
                processed_seeds += 1
                save_state_atomic(state_file, next_mode_state(state, mode, idx + 1))
                limiter.wait()
            else:
                logger.warning(
                    "%s stopped to protect cursor idx=%s mode=%s; rerun will resume same seed",
                    spec.source,
                    idx,
                    mode,
                )
                break

    logger.info(
        "finished source=%s mode=%s part=%s processed_seeds=%s written=%s",
        config.source,
        mode,
        part,
        processed_seeds,
        written,
    )
