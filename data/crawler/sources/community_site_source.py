from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from ..checkpoint import get_mode_cursor, load_state, next_mode_state, save_state_atomic
from ..rate_limiter import RateLimiter
from ..runtime import AppConfig, filter_seeds_for_part, load_seed_jsonl, output_dir, stable_hash, state_path, utc_now_iso
from ..writer import JsonlWriter
from .source_common import build_query, discover_candidate_urls, fetch_html, make_source_place_id, unique_texts


@dataclass
class CommunitySourceSpec:
    source: str
    domain: str
    source_search_url: str
    allowed_modes: set[str]
    extra_domains: tuple[str, ...] = ()
    extra_search_urls: tuple[str, ...] = ()


def _extract_post_bundle(url: str, html: str) -> Tuple[str, str, List[str]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")

    title = None
    meta_title = soup.select_one("meta[property='og:title']")
    if meta_title:
        title = meta_title.get("content")
    if not title and soup.title:
        title = soup.title.get_text(" ", strip=True)
    if not title:
        h1 = soup.select_one("h1")
        if h1:
            title = h1.get_text(" ", strip=True)
    if not title:
        title = url

    content_chunks: List[str] = []
    for selector in ["article p", "main p", "div.content p", "[class*='content'] p", "p"]:
        for node in soup.select(selector):
            txt = node.get_text(" ", strip=True)
            content_chunks.append(txt)
        if content_chunks:
            break

    content_list = unique_texts(content_chunks, min_len=10, max_items=8)
    content = "\n".join(content_list) if content_list else (soup.get_text(" ", strip=True)[:1200] if soup else "")

    comment_chunks: List[str] = []
    for selector in [
        "[class*='comment'] p",
        "[class*='comment'] span",
        "ul li [class*='reply']",
        "ul li p",
    ]:
        for node in soup.select(selector):
            comment_chunks.append(node.get_text(" ", strip=True))
        if comment_chunks:
            break

    comments = unique_texts(comment_chunks, min_len=2, max_items=30)
    return title[:500], content[:5000], comments


def _write_search_result(writer: JsonlWriter, spec: CommunitySourceSpec, seed: Dict[str, Any], routes, candidates) -> int:
    if not candidates:
        return 0
    source_place_id = make_source_place_id(spec.source, seed, candidates[0] if candidates else None)
    writer.write(
        {
            "source": spec.source,
            "source_place_id": source_place_id,
            "collected_at": utc_now_iso(),
            "query": build_query(seed),
            "routes": routes,
            "candidate_urls": candidates,
        }
    )
    return 1


def _write_post_rows(writer: JsonlWriter, spec: CommunitySourceSpec, seed: Dict[str, Any], candidates: List[str]) -> int:
    written = 0
    source_place_id = make_source_place_id(spec.source, seed, candidates[0] if candidates else None)

    for url in candidates[:3]:
        try:
            html = fetch_html(url)
            title, content, comments = _extract_post_bundle(url, html)
        except Exception:
            continue

        source_post_id = stable_hash(f"{spec.source}|{url}|{title}")[:24]
        writer.write(
            {
                "source": spec.source,
                "source_post_id": source_post_id,
                "source_place_id": source_place_id,
                "collected_at": utc_now_iso(),
                "title": title,
                "content": content,
                "url": url,
                "comment_count_hint": len(comments),
            }
        )
        written += 1

    return written


def _write_comment_rows(writer: JsonlWriter, spec: CommunitySourceSpec, seed: Dict[str, Any], candidates: List[str]) -> int:
    written = 0
    source_place_id = make_source_place_id(spec.source, seed, candidates[0] if candidates else None)

    for url in candidates[:2]:
        try:
            html = fetch_html(url)
            title, _content, comments = _extract_post_bundle(url, html)
        except Exception:
            continue

        source_post_id = stable_hash(f"{spec.source}|{url}|{title}")[:24]
        if comments:
            for idx, c in enumerate(comments[:20]):
                writer.write(
                    {
                        "source": spec.source,
                        "source_post_id": source_post_id,
                        "source_review_id": stable_hash(f"{source_post_id}|{idx}|{c}")[:24],
                        "source_place_id": source_place_id,
                        "collected_at": utc_now_iso(),
                        "comment_text": c,
                        "url": url,
                    }
                )
                written += 1

    return written


def run_community_source(part: int, mode: str, config: AppConfig, logger, spec: CommunitySourceSpec) -> None:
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
        "comment": "comment.jsonl",
        "search_result": "search_result.jsonl",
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
                    written += _write_post_rows(writer, spec, seed, candidates)
                else:
                    written += _write_comment_rows(writer, spec, seed, candidates)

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
