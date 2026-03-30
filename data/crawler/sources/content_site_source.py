from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List

from ..checkpoint import get_mode_cursor, load_state, next_mode_state, save_state_atomic
from ..rate_limiter import RateLimiter
from ..runtime import AppConfig, filter_seeds_for_part, load_seed_jsonl, output_dir, state_path, utc_now_iso
from ..schema_normalize import normalize_place
from ..writer import JsonlWriter
from .source_common import (
    discover_candidate_urls,
    extract_json_ld_objects,
    fetch_html,
    is_noise_review_text,
    make_source_place_id,
    seed_menu_fallback,
    unique_texts,
)


@dataclass
class ContentSourceSpec:
    source: str
    domain: str
    source_search_url: str
    allowed_modes: set[str]
    extra_domains: tuple[str, ...] = ()
    extra_search_urls: tuple[str, ...] = ()


def _pick_first_match(patterns: List[str], text: str) -> str | None:
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def _extract_place_from_html(source: str, html: str, seed: Dict[str, Any]) -> Dict[str, Any]:
    from bs4 import BeautifulSoup

    jsonlds = extract_json_ld_objects(html)

    name = None
    category = seed.get("category")
    phone = seed.get("phone")
    lat = seed.get("lat")
    lng = seed.get("lng")
    business_hours = seed.get("business_hours_raw")

    for obj in jsonlds:
        typ = str(obj.get("@type") or "").lower()
        if typ in {"restaurant", "localbusiness"} or "restaurant" in typ:
            name = obj.get("name") or name
            phone = obj.get("telephone") or phone
            geo = obj.get("geo") if isinstance(obj.get("geo"), dict) else {}
            lat = geo.get("latitude") or lat
            lng = geo.get("longitude") or lng
            if isinstance(obj.get("servesCuisine"), str):
                category = obj.get("servesCuisine")
            if isinstance(obj.get("openingHours"), str):
                business_hours = obj.get("openingHours")

    soup = BeautifulSoup(html, "html.parser")
    if not name:
        title_meta = soup.select_one("meta[property='og:title']")
        if title_meta:
            name = title_meta.get("content")
    if not name and soup.title:
        name = soup.title.get_text(" ", strip=True)
    if not name:
        h1 = soup.select_one("h1")
        if h1:
            name = h1.get_text(" ", strip=True)

    if not business_hours:
        business_hours = _pick_first_match(
            [r"운영시간\s*[:：]\s*([^<\n]+)", r"영업시간\s*[:：]\s*([^<\n]+)", r"hours\s*[:：]\s*([^<\n]+)"],
            html,
        )

    if not phone:
        phone = _pick_first_match([r"(0\d{1,2}-\d{3,4}-\d{4})", r"(0507-\d{3,4}-\d{4})"], html)

    if not lat:
        lat = _pick_first_match([r'"latitude"\s*:\s*"?([0-9]+\.[0-9]+)"?', r'"y"\s*:\s*"?([0-9]+\.[0-9]+)"?'], html)
    if not lng:
        lng = _pick_first_match([r'"longitude"\s*:\s*"?([0-9]+\.[0-9]+)"?', r'"x"\s*:\s*"?([0-9]+\.[0-9]+)"?'], html)

    payload = {
        "name": name or seed.get("name"),
        "category": category,
        "district": seed.get("district"),
        "road_address": seed.get("road_address"),
        "jibun_address": seed.get("jibun_address"),
        "phone": phone,
        "business_hours_raw": business_hours,
        "kakao_rate": None,
        "naver_rate": None,
        "lat": lat,
        "lng": lng,
        "waiting": None,
        "keyword": None,
    }
    out = normalize_place(payload)
    out["raw_rating"] = _pick_first_match([r"([0-9]\.[0-9])\s*/\s*5", r"평점\s*([0-9]\.[0-9])", r"rating\s*([0-9]\.[0-9])"], html)
    out["source_hint"] = source
    return out


def _extract_reviews(source: str, source_place_id: str, html: str, seed: Dict[str, Any]) -> List[Dict[str, Any]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    texts: List[str] = []

    for selector in [
        "[class*='review'] p",
        "[class*='review'] span",
        "[class*='comment'] p",
        "[class*='comment'] span",
        "li p",
    ]:
        for node in soup.select(selector):
            texts.append(node.get_text(" ", strip=True))
        if texts:
            break

    if not texts:
        for obj in extract_json_ld_objects(html):
            review = obj.get("review")
            if isinstance(review, dict):
                txt = review.get("reviewBody") or review.get("description")
                if isinstance(txt, str):
                    texts.append(txt)
            elif isinstance(review, list):
                for r in review:
                    if isinstance(r, dict):
                        txt = r.get("reviewBody") or r.get("description")
                        if isinstance(txt, str):
                            texts.append(txt)

    rows: List[Dict[str, Any]] = []
    valid_texts = [x for x in unique_texts(texts, min_len=8, max_items=40) if not is_noise_review_text(x)]
    for idx, text in enumerate(valid_texts):
        rows.append(
            {
                "source": source,
                "source_place_id": source_place_id,
                "source_review_id": make_source_place_id(f"{source}_review", seed, f"{idx}|{text}"),
                "collected_at": utc_now_iso(),
                "review_text": text,
                "seed_name": seed.get("name"),
                "raw": {"kind": "content_page"},
            }
        )

    return rows


def _extract_menus(source: str, source_place_id: str, html: str, seed: Dict[str, Any]) -> List[Dict[str, Any]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    texts: List[str] = []

    for selector in [
        "[class*='menu'] li",
        "[class*='menu'] p",
        "[class*='item'] li",
        "[class*='price']",
    ]:
        for node in soup.select(selector):
            texts.append(node.get_text(" ", strip=True))
        if texts:
            break

    if not texts:
        for obj in extract_json_ld_objects(html):
            menu = obj.get("hasMenu") or obj.get("menu")
            if isinstance(menu, str):
                texts.append(menu)
            elif isinstance(menu, list):
                texts.extend(str(x) for x in menu)

    rows: List[Dict[str, Any]] = []
    for idx, menu in enumerate(unique_texts(texts, min_len=2, max_items=40)):
        rows.append(
            {
                "source": source,
                "source_place_id": source_place_id,
                "menu_id": make_source_place_id(f"{source}_menu", seed, f"{idx}|{menu}"),
                "collected_at": utc_now_iso(),
                "menu_name": menu,
                "raw": {"kind": "content_page"},
            }
        )

    if not rows:
        return seed_menu_fallback(source, source_place_id, seed)
    return rows


def _extract_waiting(source: str, source_place_id: str, html: str, seed: Dict[str, Any]) -> Dict[str, Any] | None:
    wait_val = _pick_first_match(
        [r"웨이팅\s*[:：]?\s*([0-9]{1,3})\s*분", r"대기\s*[:：]?\s*([0-9]{1,3})\s*분", r"waiting\s*[:：]?\s*([0-9]{1,3})\s*min"],
        html,
    )

    if wait_val is None:
        raw = seed.get("raw") if isinstance(seed.get("raw"), dict) else {}
        pred = raw.get("waiting_prediction") if isinstance(raw, dict) else None
        if isinstance(pred, dict):
            overall = pred.get("overall_stats") if isinstance(pred.get("overall_stats"), dict) else {}
            if overall.get("average_minutes") is not None:
                wait_val = str(overall.get("average_minutes"))

    if wait_val is None:
        return None

    return {
        "source": source,
        "source_place_id": source_place_id,
        "collected_at": utc_now_iso(),
        "estimated_wait_minutes": float(wait_val),
        "raw": {"kind": "content_page_waiting"},
    }


def run_content_site_source(part: int, mode: str, config: AppConfig, logger, spec: ContentSourceSpec) -> None:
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
        "place": "place.jsonl",
        "review": "review.jsonl",
        "menu": "menu.jsonl",
        "search_result": "search_result.jsonl",
        "waiting_snapshot": "waiting_snapshot.jsonl",
    }[mode]

    limiter = RateLimiter(base_ms=config.sleep_base_ms)
    processed_seeds = 0
    written = 0

    with JsonlWriter(os.path.join(out_dir, out_name)) as writer:
        for idx in range(cursor, len(part_seeds)):
            if config.max_items is not None and processed_seeds >= config.max_items:
                break

            seed = part_seeds[idx]
            discovered_urls: List[str] = []
            routes: List[Dict[str, Any]] = []
            selected_url: str | None = None
            html: str | None = None
            seed_completed = False

            try:
                discovered_urls, routes = discover_candidate_urls(
                    seed=seed,
                    domain=spec.domain,
                    source_search_url=spec.source_search_url,
                    max_links=6,
                    extra_domains=spec.extra_domains,
                    extra_search_urls=spec.extra_search_urls,
                )

                for u in discovered_urls[:3]:
                    try:
                        html = fetch_html(u)
                        selected_url = u
                        break
                    except Exception:
                        continue

                source_place_id = make_source_place_id(spec.source, seed, selected_url)

                if mode == "search_result":
                    if discovered_urls:
                        writer.write(
                            {
                                "source": spec.source,
                                "source_place_id": source_place_id,
                                "collected_at": utc_now_iso(),
                                "query": " ".join(
                                    x
                                    for x in [
                                        str(seed.get("district") or ""),
                                        str(seed.get("name") or ""),
                                        str(seed.get("road_address") or ""),
                                    ]
                                    if x
                                ).strip(),
                                "routes": routes,
                                "candidate_urls": discovered_urls,
                            }
                        )
                        written += 1

                elif mode == "place":
                    normalized = _extract_place_from_html(spec.source, html, seed) if html else normalize_place(seed)
                    writer.write(
                        {
                            **normalized,
                            "source": spec.source,
                            "source_place_id": source_place_id,
                            "collected_at": utc_now_iso(),
                            "raw": {
                                "routes": routes,
                                "selected_url": selected_url,
                                "candidate_urls": discovered_urls,
                            },
                        }
                    )
                    written += 1

                elif mode == "review":
                    rows = _extract_reviews(spec.source, source_place_id, html, seed) if html else []
                    for row in rows:
                        writer.write(row)
                        written += 1

                elif mode == "menu":
                    rows = _extract_menus(spec.source, source_place_id, html, seed) if html else seed_menu_fallback(
                        spec.source, source_place_id, seed
                    )
                    for row in rows:
                        writer.write(row)
                        written += 1

                else:  # waiting_snapshot
                    row = _extract_waiting(spec.source, source_place_id, html or "", seed)
                    if row:
                        writer.write(row)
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
        config.source,
        mode,
        part,
        processed_seeds,
        written,
    )
