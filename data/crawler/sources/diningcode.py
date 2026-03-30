from __future__ import annotations

import os
import re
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
    seed_review_fallback,
    unique_texts,
)

ALLOWED_MODES = {"place", "review", "menu", "search_result"}
SOURCE_SEARCH_URL = "https://www.diningcode.com/list.dc?query={query}"
DOMAIN = "diningcode.com"


def _is_substantive_review_text(text: str) -> bool:
    normalized = re.sub(r"\s+", " ", str(text or "")).strip()
    if not normalized:
        return False
    if is_noise_review_text(normalized):
        return False

    date_only_patterns = (
        r"^[^0-9가-힣]{0,8}[0-9A-Za-z가-힣_]{1,24}\s*20\d{2}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일,?$",
        r"^[^0-9가-힣]{0,8}[0-9A-Za-z가-힣_]{1,24}\s*20\d{2}[./-]\d{1,2}[./-]\d{1,2},?$",
        r"^20\d{2}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일,?$",
        r"^20\d{2}[./-]\d{1,2}[./-]\d{1,2},?$",
    )
    if any(re.search(pat, normalized) for pat in date_only_patterns):
        return False
    if len(normalized) <= 42 and re.search(r"20\d{2}\D{0,3}\d{1,2}\D{0,3}\d{1,2}", normalized):
        return False

    if len(normalized) >= 20:
        return True

    content_keywords = ("맛", "친절", "추천", "빵", "커피", "디저트", "분위기", "재방문", "가격", "웨이팅", "대기")
    return len(normalized) >= 8 and any(keyword in normalized for keyword in content_keywords)


def _extract_place_from_html(html: str, seed: Dict[str, Any]) -> Dict[str, Any]:
    from bs4 import BeautifulSoup

    jsonlds = extract_json_ld_objects(html)
    name = None
    category = seed.get("category")
    phone = seed.get("phone")
    lat = seed.get("lat")
    lng = seed.get("lng")

    rating = None
    for obj in jsonlds:
        typ = str(obj.get("@type") or "")
        if "Restaurant" in typ or typ.lower() in {"restaurant", "localbusiness"}:
            name = obj.get("name") or name
            phone = obj.get("telephone") or phone
            geo = obj.get("geo") if isinstance(obj.get("geo"), dict) else {}
            lat = geo.get("latitude") or lat
            lng = geo.get("longitude") or lng
            agg = obj.get("aggregateRating") if isinstance(obj.get("aggregateRating"), dict) else {}
            rating = agg.get("ratingValue") or rating
            if isinstance(obj.get("servesCuisine"), str):
                category = obj.get("servesCuisine")

    soup = BeautifulSoup(html, "html.parser")
    if not name:
        meta = soup.select_one("meta[property='og:title']")
        if meta:
            name = meta.get("content")
    if not name and soup.title:
        name = soup.title.get_text(" ", strip=True)

    if rating is None:
        m = re.search(r"([0-9]\.[0-9])\s*/\s*5", html)
        if m:
            rating = m.group(1)

    payload = {
        "name": name or seed.get("name"),
        "category": category,
        "district": seed.get("district"),
        "road_address": seed.get("road_address"),
        "jibun_address": seed.get("jibun_address"),
        "phone": phone,
        "business_hours_raw": seed.get("business_hours_raw"),
        "kakao_rate": None,
        "naver_rate": rating,
        "lat": lat,
        "lng": lng,
        "waiting": None,
        "keyword": None,
    }
    return normalize_place(payload)


def _extract_reviews(source_place_id: str, html: str, seed: Dict[str, Any]) -> List[Dict[str, Any]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    texts: List[str] = []
    # Prefer concrete review body blocks first; generic review selectors include author/date metadata.
    specific_selectors = [
        ".review_contents",
        ".review_content",
        "[class*='review_contents']",
        "[class*='review_content']",
    ]
    for selector in specific_selectors:
        for node in soup.select(selector):
            texts.append(node.get_text(" ", strip=True))
        if texts:
            break
    if not texts:
        for selector in ["[class*='review'] p", "[class*='review'] span", "[class*='comment'] p", "li p"]:
            for node in soup.select(selector):
                texts.append(node.get_text(" ", strip=True))
            if texts:
                break

    rows: List[Dict[str, Any]] = []
    for idx, text in enumerate(unique_texts(texts, min_len=8, max_items=30)):
        if not _is_substantive_review_text(text):
            continue
        rows.append(
            {
                "source": "diningcode",
                "source_place_id": source_place_id,
                "source_review_id": make_source_place_id("diningcode_review", seed, f"{idx}|{text}"),
                "collected_at": utc_now_iso(),
                "review_text": text,
                "seed_name": seed.get("name"),
                "raw": {"kind": "diningcode_page"},
            }
        )
    if not rows:
        return seed_review_fallback("diningcode", source_place_id, seed)
    return rows


def _extract_menus(source_place_id: str, html: str, seed: Dict[str, Any]) -> List[Dict[str, Any]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    texts: List[str] = []
    for selector in ["[class*='menu'] li", "[class*='menu'] p", "[class*='price']"]:
        for node in soup.select(selector):
            texts.append(node.get_text(" ", strip=True))
        if texts:
            break

    menu_names = unique_texts(texts, min_len=2, max_items=30)
    rows: List[Dict[str, Any]] = []
    for idx, menu in enumerate(menu_names):
        rows.append(
            {
                "source": "diningcode",
                "source_place_id": source_place_id,
                "menu_id": make_source_place_id("diningcode_menu", seed, f"{idx}|{menu}"),
                "collected_at": utc_now_iso(),
                "menu_name": menu,
                "raw": {"kind": "diningcode_page"},
            }
        )
    if not rows:
        return seed_menu_fallback("diningcode", source_place_id, seed)
    return rows


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    if mode not in ALLOWED_MODES:
        raise ValueError(f"Unsupported mode for diningcode: {sorted(ALLOWED_MODES)}")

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

            try:
                discovered_urls, routes = discover_candidate_urls(
                    seed=seed,
                    domain=DOMAIN,
                    source_search_url=SOURCE_SEARCH_URL,
                    max_links=5,
                )
                for u in discovered_urls[:3]:
                    try:
                        html = fetch_html(u)
                        selected_url = u
                        break
                    except Exception:
                        continue

                source_place_id = make_source_place_id("diningcode", seed, selected_url)

                if mode == "search_result":
                    writer.write(
                        {
                            "source": "diningcode",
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
                    normalized = _extract_place_from_html(html, seed) if html else normalize_place(seed)
                    writer.write(
                        {
                            **normalized,
                            "source": "diningcode",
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
                    rows = _extract_reviews(source_place_id, html, seed) if html else seed_review_fallback(
                        "diningcode", source_place_id, seed
                    )
                    for row in rows:
                        writer.write(row)
                        written += 1

                else:  # menu
                    rows = _extract_menus(source_place_id, html, seed) if html else seed_menu_fallback(
                        "diningcode", source_place_id, seed
                    )
                    for row in rows:
                        writer.write(row)
                        written += 1

            except Exception as exc:
                logger.exception("diningcode crawl failed idx=%s name=%s mode=%s err=%s", idx, seed.get("name"), mode, exc)
            finally:
                processed_seeds += 1
                save_state_atomic(state_file, next_mode_state(state, mode, idx + 1))
                limiter.wait()

    logger.info(
        "finished source=%s mode=%s part=%s processed_seeds=%s written=%s",
        config.source,
        mode,
        part,
        processed_seeds,
        written,
    )

