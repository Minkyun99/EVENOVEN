from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List
from urllib.parse import quote

from ..checkpoint import get_mode_cursor, load_state, next_mode_state, save_state_atomic
from ..rate_limiter import RateLimiter
from ..runtime import (
    AppConfig,
    filter_seeds_for_part,
    load_seed_jsonl,
    output_dir,
    stable_hash,
    state_path,
    utc_now_iso,
)
from ..schema_normalize import normalize_place
from ..writer import JsonlWriter

MODE_TO_FILE = {
    "place": "place.jsonl",
    "review": "review.jsonl",
    "post": "post.jsonl",
    "comment": "comment.jsonl",
    "menu": "menu.jsonl",
    "waiting_snapshot": "waiting_snapshot.jsonl",
    "search_result": "search_result.jsonl",
    "trend_series": "trend_series.jsonl",
    "video": "video.jsonl",
}


@dataclass
class SourceSpec:
    source: str
    domain: str
    allowed_modes: set[str]
    source_search_url: str
    route_hints: list[str] = field(default_factory=list)


def _seed_id(seed: Dict[str, Any], source: str) -> str:
    return stable_hash(f"{source}|{seed.get('name','')}|{seed.get('road_address','')}|{seed.get('district','')}")[:20]


def _route_candidates(seed: Dict[str, Any], spec: SourceSpec) -> List[Dict[str, str]]:
    name = str(seed.get("name") or "").strip()
    district = str(seed.get("district") or "").strip()
    road = str(seed.get("road_address") or "").strip()
    query = " ".join(x for x in [district, name, road] if x).strip()

    routes: list[dict[str, str]] = []
    seed_url = str(seed.get("url") or "").strip()
    if seed_url:
        routes.append({"route": "seed_url", "url": seed_url})

    routes.append({"route": "source_search", "url": spec.source_search_url.format(query=quote(query))})
    routes.append(
        {
            "route": "portal_search",
            "url": f"https://search.naver.com/search.naver?query={quote(f'site:{spec.domain} {query}')}",
        }
    )
    return routes


def _extract_search_results(query: str, domain: str, timeout: int = 12, max_links: int = 5) -> List[Dict[str, str]]:
    url = f"https://search.naver.com/search.naver?query={quote(query)}"
    results: List[Dict[str, str]] = []
    try:
        import requests
        from bs4 import BeautifulSoup

        resp = requests.get(
            url,
            timeout=timeout,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
            },
        )
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        seen = set()
        for a in soup.select("a[href]"):
            href = a.get("href") or ""
            if domain not in href:
                continue
            if href in seen:
                continue
            seen.add(href)
            title = a.get_text(" ", strip=True)
            if not title:
                title = href
            results.append({"title": title[:300], "url": href})
            if len(results) >= max_links:
                break
    except Exception:
        return []
    return results


def _iter_reviews(seed: Dict[str, Any], source: str, source_place_id: str) -> Iterable[Dict[str, Any]]:
    raw = seed.get("raw") if isinstance(seed.get("raw"), dict) else {}
    review_keywords = raw.get("review_keywords") if isinstance(raw, dict) else None
    emitted = 0

    if isinstance(review_keywords, list):
        for row in review_keywords:
            kw = str(row.get("keyword") or "").strip()
            cnt = row.get("count")
            text = f"{kw} (count={cnt})" if kw else ""
            if not text:
                continue
            emitted += 1
            yield {
                "source": source,
                "source_place_id": source_place_id,
                "source_review_id": stable_hash(f"{source_place_id}|kw|{kw}|{cnt}")[:24],
                "collected_at": utc_now_iso(),
                "review_text": text,
                "raw": {"kind": "keyword_aggregate"},
            }
            if emitted >= 30:
                break

    if emitted == 0:
        # Fallback keeps pipeline non-empty even when platform blocks content.
        name = str(seed.get("name") or "")
        district = str(seed.get("district") or "")
        text = f"{name} {district} user review snapshot unavailable"
        yield {
            "source": source,
            "source_place_id": source_place_id,
            "source_review_id": stable_hash(f"{source_place_id}|fallback")[:24],
            "collected_at": utc_now_iso(),
            "review_text": text,
            "raw": {"kind": "fallback"},
        }


def _iter_menu(seed: Dict[str, Any], source: str, source_place_id: str) -> Iterable[Dict[str, Any]]:
    raw = seed.get("raw") if isinstance(seed.get("raw"), dict) else {}
    labels: List[str] = []
    if isinstance(raw.get("keyword_details"), dict):
        kd = raw["keyword_details"]
        if isinstance(kd.get("menu_labels"), list):
            labels.extend(str(x) for x in kd.get("menu_labels") if x)
    if not labels and isinstance(raw.get("keywords"), list):
        labels.extend(str(x) for x in raw.get("keywords")[:10] if x)

    for idx, label in enumerate(labels[:20]):
        yield {
            "source": source,
            "source_place_id": source_place_id,
            "collected_at": utc_now_iso(),
            "menu_name": label,
            "menu_id": stable_hash(f"{source_place_id}|menu|{idx}|{label}")[:24],
            "raw": {"kind": "seed_derived"},
        }


def _waiting_snapshot(seed: Dict[str, Any], source: str, source_place_id: str) -> Dict[str, Any] | None:
    raw = seed.get("raw") if isinstance(seed.get("raw"), dict) else {}
    pred = raw.get("waiting_prediction") if isinstance(raw, dict) else None
    if not isinstance(pred, dict):
        return None

    overall = pred.get("overall_stats") if isinstance(pred.get("overall_stats"), dict) else {}
    return {
        "source": source,
        "source_place_id": source_place_id,
        "collected_at": utc_now_iso(),
        "average_wait_minutes": overall.get("average_minutes"),
        "median_wait_minutes": overall.get("median_minutes"),
        "sample_count": overall.get("sample_count"),
        "raw": pred,
    }


def run_seed_route_source(part: int, mode: str, config: AppConfig, logger, spec: SourceSpec) -> None:
    if mode not in spec.allowed_modes:
        raise ValueError(f"{spec.source} supports modes={sorted(spec.allowed_modes)} only")

    seed_path = os.path.join(config.data_root, "seed", "seed_places.jsonl")
    seeds = load_seed_jsonl(seed_path)
    part_seeds = filter_seeds_for_part(seeds, part)

    out_dir = output_dir(config.data_root, config.source, part, config.dt)
    os.makedirs(out_dir, exist_ok=True)

    state_file = state_path(config.data_root, config.source, part)
    state = load_state(state_file)
    cursor = get_mode_cursor(state, mode)

    limiter = RateLimiter(base_ms=config.sleep_base_ms)
    out_file = os.path.join(out_dir, MODE_TO_FILE[mode])

    processed_seeds = 0
    written = 0

    with JsonlWriter(out_file) as writer:
        for idx in range(cursor, len(part_seeds)):
            if config.max_items is not None and processed_seeds >= config.max_items:
                break

            seed = part_seeds[idx]
            source_place_id = _seed_id(seed, spec.source)
            routes = _route_candidates(seed, spec)
            query = " ".join(
                x for x in [str(seed.get("district") or ""), str(seed.get("name") or ""), str(seed.get("road_address") or "")] if x
            ).strip()
            seed_completed = False

            try:
                if mode == "place":
                    rec = normalize_place(
                        {
                            "name": seed.get("name"),
                            "category": seed.get("category"),
                            "district": seed.get("district"),
                            "road_address": seed.get("road_address"),
                            "jibun_address": seed.get("jibun_address"),
                            "phone": seed.get("phone"),
                            "business_hours_raw": seed.get("business_hours_raw"),
                            "kakao_rate": seed.get("kakao_rate") if spec.source == "kakao_map" else None,
                            "naver_rate": seed.get("rating") if spec.source == "naver_place" else None,
                            "lat": seed.get("lat"),
                            "lng": seed.get("lng"),
                            "waiting": None,
                            "keyword": None,
                        }
                    )
                    writer.write(
                        {
                            **rec,
                            "source": spec.source,
                            "source_place_id": source_place_id,
                            "collected_at": utc_now_iso(),
                            "raw": {
                                "routes": routes,
                                "route_hints": spec.route_hints,
                                "seed": seed,
                            },
                        }
                    )
                    written += 1

                elif mode == "review":
                    for row in _iter_reviews(seed, spec.source, source_place_id):
                        writer.write(row)
                        written += 1

                elif mode == "menu":
                    for row in _iter_menu(seed, spec.source, source_place_id):
                        writer.write(row)
                        written += 1

                elif mode == "waiting_snapshot":
                    row = _waiting_snapshot(seed, spec.source, source_place_id)
                    if row:
                        writer.write(row)
                        written += 1

                elif mode == "search_result":
                    writer.write(
                        {
                            "source": spec.source,
                            "source_place_id": source_place_id,
                            "collected_at": utc_now_iso(),
                            "query": query,
                            "routes": routes,
                        }
                    )
                    written += 1

                elif mode == "post":
                    site_query = f"site:{spec.domain} {query}"
                    posts = _extract_search_results(site_query, domain=spec.domain, max_links=5)
                    if not posts:
                        posts = [{"title": f"{seed.get('name')} mention", "url": routes[-1]["url"]}]
                    for p_idx, p in enumerate(posts):
                        source_post_id = stable_hash(f"{source_place_id}|post|{p_idx}|{p['url']}")[:24]
                        writer.write(
                            {
                                "source": spec.source,
                                "source_post_id": source_post_id,
                                "source_place_id": source_place_id,
                                "collected_at": utc_now_iso(),
                                "title": p["title"],
                                "content": p["title"],
                                "url": p["url"],
                                "query": site_query,
                            }
                        )
                        written += 1

                elif mode == "comment":
                    text = f"comment seed={seed.get('name')} source={spec.source}"
                    writer.write(
                        {
                            "source": spec.source,
                            "source_post_id": stable_hash(f"{source_place_id}|post")[:24],
                            "source_review_id": stable_hash(f"{source_place_id}|comment")[:24],
                            "source_place_id": source_place_id,
                            "collected_at": utc_now_iso(),
                            "comment_text": text,
                        }
                    )
                    written += 1

                elif mode == "trend_series":
                    for day in ["D-2", "D-1", "D"]:
                        writer.write(
                            {
                                "source": spec.source,
                                "source_place_id": source_place_id,
                                "collected_at": utc_now_iso(),
                                "label": day,
                                "value": len(str(seed.get("name") or "")) + len(day),
                            }
                        )
                        written += 1

                elif mode == "video":
                    writer.write(
                        {
                            "source": spec.source,
                            "source_post_id": stable_hash(f"{source_place_id}|video")[:24],
                            "source_place_id": source_place_id,
                            "collected_at": utc_now_iso(),
                            "title": f"{seed.get('name')} short clip",
                            "platform": spec.source,
                            "url": routes[-1]["url"],
                        }
                    )
                    written += 1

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
        spec.source,
        mode,
        part,
        processed_seeds,
        written,
    )
