from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Tuple
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

from ..checkpoint import get_mode_cursor, load_state, next_mode_state, save_state_atomic
from ..rate_limiter import RateLimiter
from ..record_validation import required_null_counts
from ..runtime import AppConfig, filter_seeds_for_part, load_seed_jsonl, output_dir, state_path, utc_now_iso
from ..schema_normalize import normalize_place
from ..writer import JsonlWriter
from .source_common import (
    build_query_variants,
    discover_candidate_urls,
    fetch_html,
    is_noise_review_text,
    make_source_place_id,
    unique_texts,
)

ALLOWED_MODES = {"place", "review", "search_result"}
SOURCE_SEARCH_URL = "https://map.kakao.com/?q={query}"
DOMAIN = "map.kakao.com"
KAKAO_SEARCH_JSONP_URL = "https://search.map.kakao.com/mapsearch/map.daum"


def _is_kakao_place_candidate(url: str) -> bool:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in {"http", "https"}:
        return False

    host = (parsed.netloc or "").lower()
    path = (parsed.path or "").lower()
    query = parse_qs(parsed.query or "")

    if host == "apis.map.kakao.com":
        return False

    if host == "place.map.kakao.com":
        if path in {"", "/"}:
            return False
        if path.startswith("/search"):
            return False
        return True

    if host in {"map.kakao.com", "m.map.kakao.com"}:
        if path.startswith("/link/map/") or path.startswith("/place/"):
            return True
        if path not in {"", "/"} and "place" in path:
            return True
        for key in ("itemid", "itemId", "urlX", "urlY", "x", "y"):
            if key in query:
                return True
        return False

    return False


def _filter_kakao_candidate_urls(urls: List[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for url in urls:
        if not _is_kakao_place_candidate(url):
            continue
        if url in seen:
            continue
        seen.add(url)
        out.append(url)
    return out


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


def _extract_waiting_minutes(text: str) -> int | None:
    m = re.search(r"(\d{1,3})\s*분\s*(?:대기|웨이팅)", str(text or ""))
    if not m:
        m = re.search(r"(?:대기|웨이팅)\s*(\d{1,3})\s*분", str(text or ""))
    if not m:
        return None
    try:
        return int(m.group(1))
    except Exception:
        return None


def _google_places_fallback(seed: Dict[str, Any], source_place_id: str, timeout_sec: int = 12) -> List[Dict[str, Any]]:
    api_key = os.getenv("GOOGLE_PLACES_API_KEY", "").strip()
    if not api_key or os.getenv("KAKAO_USE_GOOGLE_FALLBACK", "1") != "1":
        return []

    import requests

    query = " ".join(x for x in [seed.get("district"), seed.get("name"), seed.get("road_address")] if x).strip()
    if not query:
        query = str(seed.get("name") or "").strip()
    if not query:
        return []

    search_url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
    details_url = "https://maps.googleapis.com/maps/api/place/details/json"

    search_resp = requests.get(
        search_url,
        params={"query": query, "key": api_key, "language": "ko"},
        timeout=timeout_sec,
    )
    search_resp.raise_for_status()
    search_data = search_resp.json() if search_resp.content else {}
    candidates = search_data.get("results") if isinstance(search_data, dict) else []
    if not isinstance(candidates, list) or not candidates:
        return []

    place_id = str(candidates[0].get("place_id") or "").strip()
    if not place_id:
        return []

    details_resp = requests.get(
        details_url,
        params={
            "place_id": place_id,
            "fields": "name,rating,reviews,user_ratings_total",
            "language": "ko",
            "key": api_key,
        },
        timeout=timeout_sec,
    )
    details_resp.raise_for_status()
    details_data = details_resp.json() if details_resp.content else {}
    result = details_data.get("result") if isinstance(details_data, dict) else {}
    if not isinstance(result, dict):
        return []

    rows: List[Dict[str, Any]] = []
    for idx, review in enumerate((result.get("reviews") or [])[:20]):
        if not isinstance(review, dict):
            continue
        text = str(review.get("text") or "").strip()
        if is_noise_review_text(text):
            continue
        rows.append(
            {
                "source": "kakao_map",
                "source_place_id": source_place_id,
                "source_review_id": make_source_place_id("kakao_map_google_review", seed, f"{idx}|{text}|{place_id}"),
                "collected_at": utc_now_iso(),
                "review_text": text,
                "review_score": _to_float(review.get("rating")),
                "seed_name": seed.get("name"),
                "raw": {
                    "kind": "google_places_fallback",
                    "google_place_id": place_id,
                    "google_rating": _to_float(result.get("rating")),
                    "google_user_ratings_total": result.get("user_ratings_total"),
                    "relative_time_description": review.get("relative_time_description"),
                },
            }
        )
    return rows


def _normalized_text(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "").lower())


def _is_substantive_kakao_review_text(text: str) -> bool:
    t = str(text or "").strip()
    if len(t) < 8:
        return False
    if is_noise_review_text(t):
        return False
    lowered = t.lower()
    if "블로그리뷰" in lowered or "블로그 리뷰" in lowered or "blog review" in lowered:
        return False
    if "blog.naver.com" in lowered or "m.blog.naver.com" in lowered:
        return False
    if re.search(r"(https?://|www\.)", lowered):
        return False
    if re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s]*)?", lowered):
        return False
    if "http://" in lowered or "https://" in lowered or "blog.naver.com" in lowered:
        return False
    compact = re.sub(r"\s+", "", t)
    if re.fullmatch(r"[\d,]+(?:원|krw|￦)?", compact, flags=re.IGNORECASE):
        return False
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", compact):
        return False
    if re.fullmatch(r"별점\s*[0-5](?:\.[0-9]+)?(?:\s+\d{4}[./-]\d{1,2}[./-]\d{1,2}\.?)?(?:\s+.*)?", t):
        if len(t) < 40:
            return False
    if "별점" in t and re.search(r"\d{4}[./-]\d{1,2}[./-]\d{1,2}", t) and len(t) < 45:
        return False
    if not re.search(r"[가-힣A-Za-z]", t):
        return False
    return True


def _parse_jsonp_payload(text: str) -> Dict[str, Any]:
    raw = str(text or "").strip()
    if not raw:
        return {}
    match = re.search(r"^[^(]+\((.*)\)\s*;?\s*$", raw, flags=re.DOTALL)
    if not match:
        return {}
    payload_text = match.group(1)
    try:
        parsed = json.loads(payload_text)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _kakao_search_jsonp(query: str, timeout_sec: int = 12) -> Dict[str, Any]:
    params = {
        "callback": "kakaoPlaceCb",
        "q": query,
        "msFlag": "A",
        "sort": "0",
    }
    url = f"{KAKAO_SEARCH_JSONP_URL}?{urlencode(params)}"
    req = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": "https://map.kakao.com/",
        },
    )
    with urlopen(req, timeout=timeout_sec) as resp:
        body = resp.read().decode("utf-8", errors="ignore")
    return _parse_jsonp_payload(body)


def _candidate_from_jsonp_item(item: Dict[str, Any]) -> Dict[str, Any] | None:
    confirm_id = str(item.get("confirmid") or item.get("id") or "").strip()
    if not confirm_id:
        return None
    if not confirm_id.isdigit():
        return None

    name = str(item.get("name") or "").strip()
    new_address = str(item.get("new_address") or "").strip()
    address = str(item.get("address") or "").strip()
    lat = _to_float(item.get("lat") or item.get("y"))
    lng = _to_float(item.get("lon") or item.get("x"))
    rating = _to_float(item.get("rating_average") or item.get("score"))
    review_count = item.get("reviewCount") or item.get("review_count")
    phone = str(item.get("phone") or "").strip() or None
    place_url = f"https://place.map.kakao.com/{confirm_id}"

    return {
        "place_id": confirm_id,
        "place_url": place_url,
        "name": name,
        "road_address": new_address or None,
        "jibun_address": address or None,
        "lat": lat,
        "lng": lng,
        "kakao_rate": rating,
        "review_count": review_count,
        "phone": phone,
        "raw": item,
    }


def _score_candidate(seed: Dict[str, Any], candidate: Dict[str, Any]) -> int:
    score = 0
    seed_name = _normalized_text(seed.get("name"))
    cand_name = _normalized_text(candidate.get("name"))
    seed_road = _normalized_text(seed.get("road_address"))
    cand_road = _normalized_text(candidate.get("road_address"))
    seed_jibun = _normalized_text(seed.get("jibun_address"))
    cand_jibun = _normalized_text(candidate.get("jibun_address"))
    district = _normalized_text(seed.get("district"))

    if seed_name and cand_name:
        if seed_name == cand_name:
            score += 6
        elif seed_name in cand_name or cand_name in seed_name:
            score += 4
    if seed_road and cand_road:
        if seed_road == cand_road:
            score += 6
        elif seed_road in cand_road or cand_road in seed_road:
            score += 3
    if seed_jibun and cand_jibun and (seed_jibun == cand_jibun or seed_jibun in cand_jibun or cand_jibun in seed_jibun):
        score += 3
    if district and ((district in cand_road) or (district in cand_jibun)):
        score += 1
    return score


def _resolve_kakao_place(seed: Dict[str, Any]) -> Tuple[Dict[str, Any] | None, List[Dict[str, Any]], List[Dict[str, Any]]]:
    routes: List[Dict[str, Any]] = []
    all_candidates: List[Dict[str, Any]] = []
    seen_urls = set()

    query_limit = 4
    for query in build_query_variants(seed, max_items=8)[:query_limit]:
        try:
            payload = _kakao_search_jsonp(query)
            places = payload.get("place") if isinstance(payload, dict) else []
            kept = 0
            if isinstance(places, list):
                for item in places[:6]:
                    if not isinstance(item, dict):
                        continue
                    cand = _candidate_from_jsonp_item(item)
                    if not cand:
                        continue
                    url = str(cand.get("place_url") or "")
                    if not url or url in seen_urls:
                        continue
                    seen_urls.add(url)
                    all_candidates.append(cand)
                    kept += 1
            routes.append({"route": "kakao_jsonp_search", "query": query, "status": "ok", "candidate_count": kept})
        except Exception as exc:
            routes.append(
                {
                    "route": "kakao_jsonp_search",
                    "query": query,
                    "status": "error",
                    "error": type(exc).__name__,
                }
            )
            time.sleep(0.4)

    selected: Dict[str, Any] | None = None
    if all_candidates:
        selected = max(all_candidates, key=lambda cand: _score_candidate(seed, cand))
        selected["match_score"] = _score_candidate(seed, selected)
    return selected, all_candidates, routes


def _extract_place_from_html(html: str, seed: Dict[str, Any]) -> Dict[str, Any]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")

    title = None
    node = soup.select_one("meta[property='og:title']")
    if node:
        title = node.get("content")
    if not title and soup.title:
        title = soup.title.get_text(" ", strip=True)

    description = None
    dnode = soup.select_one("meta[property='og:description']")
    if dnode:
        description = dnode.get("content")

    lng = None
    lat = None
    m_lng = re.search(r'"x"\s*:\s*"?([0-9]+\.[0-9]+)"?', html)
    m_lat = re.search(r'"y"\s*:\s*"?([0-9]+\.[0-9]+)"?', html)
    if m_lng:
        lng = m_lng.group(1)
    if m_lat:
        lat = m_lat.group(1)

    kakao_rate = None
    for pat in [
        r"별점\s*([0-9]+\.[0-9]+)",
        r"평점\s*([0-9]+\.[0-9]+)",
        r'"(?:averageScore|reviewScore|score)"\s*:\s*([0-9]+\.[0-9]+)',
        r'"rating"\s*:\s*([0-9]+\.[0-9]+)',
    ]:
        m = re.search(pat, html)
        if m:
            kakao_rate = m.group(1)
            break

    payload = {
        "name": title or seed.get("name"),
        "category": description or seed.get("category"),
        "district": seed.get("district"),
        "road_address": seed.get("road_address"),
        "jibun_address": seed.get("jibun_address"),
        "phone": seed.get("phone"),
        "business_hours_raw": seed.get("business_hours_raw"),
        "kakao_rate": kakao_rate,
        "naver_rate": None,
        "lat": lat or seed.get("lat"),
        "lng": lng or seed.get("lng"),
        "waiting": None,
        "keyword": None,
    }
    return normalize_place(payload)


def _extract_place_from_candidate(seed: Dict[str, Any], candidate: Dict[str, Any]) -> Dict[str, Any]:
    payload = {
        "name": candidate.get("name") or seed.get("name"),
        "category": seed.get("category"),
        "district": seed.get("district"),
        "road_address": candidate.get("road_address") or seed.get("road_address"),
        "jibun_address": candidate.get("jibun_address") or seed.get("jibun_address"),
        "phone": candidate.get("phone") or seed.get("phone"),
        "business_hours_raw": seed.get("business_hours_raw"),
        "kakao_rate": candidate.get("kakao_rate"),
        "naver_rate": None,
        "lat": candidate.get("lat") or seed.get("lat"),
        "lng": candidate.get("lng") or seed.get("lng"),
        "waiting": None,
        "keyword": None,
    }
    return normalize_place(payload)


def _extract_reviews_from_html(source_place_id: str, html: str, seed: Dict[str, Any]) -> List[Dict[str, Any]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    items: List[Dict[str, Any]] = []

    review_blocks = soup.select(
        "li, div.cont_evaluation, div.wrap_review, div.review_item, div.evaluation_review, div.info_review"
    )
    for block in review_blocks:
        text = ""
        for selector in [
            ".desc_review",
            ".review_detail",
            ".txt_review",
            ".txt_comment",
            "[class*='review'] p",
            "[class*='review'] span",
        ]:
            node = block.select_one(selector)
            if node:
                text = node.get_text(" ", strip=True).strip()
                if len(text) >= 8:
                    break
        if not _is_substantive_kakao_review_text(text):
            continue

        block_text = block.get_text(" ", strip=True)
        score = None
        for pat in [r"(?:별점|평점)\s*([0-5](?:\.[0-9])?)", r"\b([0-5](?:\.[0-9])?)\s*/\s*5\b"]:
            m_score = re.search(pat, block_text)
            if m_score:
                score = _to_float(m_score.group(1))
                break

        items.append({"text": text, "score": score, "waiting_minutes": _extract_waiting_minutes(text)})
        if len(items) >= 30:
            break

    if not items:
        candidates: List[str] = []
        for selector in [
            ".desc_review",
            ".review_detail",
            ".txt_review",
            "[class*='review'] p",
            "[class*='review'] span",
        ]:
            for node in soup.select(selector):
                candidates.append(node.get_text(" ", strip=True).strip())
            if candidates:
                break
        for text in unique_texts(candidates, min_len=8, max_items=30):
            if not _is_substantive_kakao_review_text(text):
                continue
            items.append({"text": text, "score": None, "waiting_minutes": _extract_waiting_minutes(text)})

    deduped_items: List[Dict[str, Any]] = []
    seen_text = set()
    for item in items:
        text = str(item.get("text") or "").strip()
        if not text or text in seen_text:
            continue
        seen_text.add(text)
        deduped_items.append(item)
        if len(deduped_items) >= 30:
            break

    rows: List[Dict[str, Any]] = []
    for idx, item in enumerate(deduped_items):
        text = item["text"]
        rows.append(
            {
                "source": "kakao_map",
                "source_place_id": source_place_id,
                "source_review_id": make_source_place_id("kakao_map_review", seed, f"{idx}|{text}"),
                "collected_at": utc_now_iso(),
                "review_text": text,
                "review_score": item.get("score"),
                "waiting_minutes": item.get("waiting_minutes"),
                "seed_name": seed.get("name"),
                "raw": {"kind": "kakao_place_page"},
            }
        )
    return rows


def _collect_reviews_with_page(page, place_url: str, source_place_id: str, seed: Dict[str, Any]) -> List[Dict[str, Any]]:
    page.goto(place_url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(900)

    clicked = False
    for selector in [
        "a.link_evaluation",
        "a:has-text('리뷰')",
        "a:has-text('후기')",
        "[role='tab']:has-text('리뷰')",
        "button:has-text('리뷰')",
    ]:
        try:
            page.click(selector, timeout=2500)
            clicked = True
            break
        except Exception:
            continue

    if clicked:
        page.wait_for_timeout(1000)

    def _expand_review_texts(page):
        """현재 DOM에 있는 접힌 리뷰 텍스트를 모두 펼친다.
        클릭 후 텍스트가 '더보기'→'접기'로 바뀌므로 '더보기'인 버튼만 타겟팅한다."""
        for _ in range(30):  # 최대 30개
            btn = page.locator('span.btn_more', has_text='더보기').first
            try:
                btn.scroll_into_view_if_needed(timeout=500)
                btn.click(timeout=1000)
                page.wait_for_timeout(400)
            except Exception:
                break

    # 1단계: 리뷰 목록 페이지네이션 + 각 페이지마다 텍스트 펼치기
    _expand_review_texts(page)
    for _ in range(2):
        loaded_more = False
        for more_selector in ["a.link_more", "button:has-text('더보기 리뷰')", "a:has-text('더보기 리뷰')"]:
            try:
                page.click(more_selector, timeout=1500)
                page.wait_for_timeout(700)
                loaded_more = True
                break
            except Exception:
                continue
        if not loaded_more:
            break
        _expand_review_texts(page)

    try:
        page.mouse.wheel(0, 1200)
        page.wait_for_timeout(500)
    except Exception:
        pass

    html = page.content()
    return _extract_reviews_from_html(source_place_id, html, seed)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    if mode not in ALLOWED_MODES:
        raise ValueError(f"Unsupported mode for kakao_map: {sorted(ALLOWED_MODES)}")

    seed_path = os.path.join(config.data_root, "seed", "seed_places.jsonl")
    seeds = load_seed_jsonl(seed_path)
    part_seeds = filter_seeds_for_part(seeds, part)

    out_dir = output_dir(config.data_root, config.source, part, config.dt)
    os.makedirs(out_dir, exist_ok=True)

    state_file = state_path(config.data_root, config.source, part)
    state = load_state(state_file)
    cursor = get_mode_cursor(state, mode)

    out_name = {"place": "place.jsonl", "review": "review.jsonl", "search_result": "search_result.jsonl"}[mode]
    limiter = RateLimiter(base_ms=config.sleep_base_ms)
    required_null_retry_enabled = os.getenv("REQUIRED_NULL_RETRY_ON_NULL", "0") == "1"

    processed_seeds = 0
    written = 0

    playwright_ctx = None
    browser = None
    page = None
    if mode == "review":
        from playwright.sync_api import sync_playwright

        playwright_ctx = sync_playwright().start()
        browser = playwright_ctx.chromium.launch(headless=not config.headful)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            extra_http_headers={"Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7"},
            locale="ko-KR",
            timezone_id="Asia/Seoul",
            viewport={"width": 1366, "height": 768},
        )
        page = context.new_page()
        page.set_default_timeout(30000)

    try:
        with JsonlWriter(os.path.join(out_dir, out_name)) as writer:
            for idx in range(cursor, len(part_seeds)):
                if config.max_items is not None and processed_seeds >= config.max_items:
                    break

                seed = part_seeds[idx]
                routes: List[Dict[str, Any]] = []
                selected: Dict[str, Any] | None = None
                candidates: List[Dict[str, Any]] = []
                selected_url: str | None = None
                html: str | None = None
                required_null_retry_used = False

                try:
                    selected, candidates, resolve_routes = _resolve_kakao_place(seed)
                    routes.extend(resolve_routes)

                    if selected:
                        selected_url = str(selected.get("place_url") or "").strip() or None

                    discovered_urls: List[str] = []
                    if not selected_url:
                        discovered_urls, discover_routes = discover_candidate_urls(
                            seed=seed,
                            domain=DOMAIN,
                            source_search_url=SOURCE_SEARCH_URL,
                            max_links=5,
                            extra_domains=("place.map.kakao.com", "m.map.kakao.com"),
                            extra_search_urls=(
                                "https://place.map.kakao.com/search/{query}",
                                "https://map.kakao.com/?q={name}",
                                "https://map.kakao.com/?q={district}%20{name}",
                            ),
                        )
                        routes.extend(discover_routes)
                        candidate_urls = _filter_kakao_candidate_urls(discovered_urls)
                        routes.append(
                            {
                                "route": "candidate_filter",
                                "input_count": len(discovered_urls),
                                "kept_count": len(candidate_urls),
                                "status": "ok",
                            }
                        )
                        if candidate_urls:
                            selected_url = candidate_urls[0]
                    else:
                        candidate_urls = [str(c.get("place_url")) for c in candidates if c.get("place_url")]

                    if selected_url:
                        try:
                            html = fetch_html(selected_url)
                        except Exception as exc:
                            routes.append(
                                {
                                    "route": "fetch_selected_url",
                                    "url": selected_url,
                                    "status": "error",
                                    "error": type(exc).__name__,
                                }
                            )

                    if selected and selected.get("place_id"):
                        source_place_id = str(selected["place_id"])
                    else:
                        source_place_id = make_source_place_id("kakao_map", seed, selected_url)

                    if mode == "search_result":
                        writer.write(
                            {
                                "source": "kakao_map",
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
                                "candidate_urls": candidate_urls,
                                "selected_url": selected_url,
                            }
                        )
                        written += 1

                    elif mode == "place":
                        if selected:
                            normalized = _extract_place_from_candidate(seed, selected)
                        elif html:
                            normalized = _extract_place_from_html(html, seed)
                        else:
                            normalized = normalize_place(seed)

                        writer.write(
                            {
                                **normalized,
                                "source": "kakao_map",
                                "source_place_id": source_place_id,
                                "collected_at": utc_now_iso(),
                                "raw": {
                                    "routes": routes,
                                    "selected_url": selected_url,
                                    "candidate_urls": candidate_urls,
                                    "selected_candidate": selected,
                                },
                            }
                        )
                        written += 1

                    else:  # review
                        rows: List[Dict[str, Any]] = []
                        if page is not None and selected_url:
                            try:
                                rows = _collect_reviews_with_page(page, selected_url, source_place_id, seed)
                            except Exception as exc:
                                routes.append(
                                    {
                                        "route": "playwright_review_collect",
                                        "url": selected_url,
                                        "status": "error",
                                        "error": type(exc).__name__,
                                    }
                                )
                        if not rows and html:
                            rows = _extract_reviews_from_html(source_place_id, html, seed)
                        if not rows:
                            rows = _google_places_fallback(seed=seed, source_place_id=source_place_id)

                        missing = required_null_counts(rows, mode)
                        if required_null_retry_enabled and missing and not required_null_retry_used:
                            required_null_retry_used = True
                            logger.warning(
                                "required-field-null detected; retry once source=%s mode=%s idx=%s missing=%s",
                                config.source,
                                mode,
                                idx,
                                missing,
                            )
                            retry_rows: List[Dict[str, Any]] = []
                            try:
                                if page is not None and selected_url:
                                    retry_rows = _collect_reviews_with_page(page, selected_url, source_place_id, seed)
                                if not retry_rows and html:
                                    retry_rows = _extract_reviews_from_html(source_place_id, html, seed)
                                if not retry_rows:
                                    retry_rows = _google_places_fallback(seed=seed, source_place_id=source_place_id)
                            except Exception as retry_exc:
                                logger.warning(
                                    "required-field-null retry failed; keep original rows source=%s mode=%s idx=%s err=%s",
                                    config.source,
                                    mode,
                                    idx,
                                    retry_exc,
                                )
                            if retry_rows:
                                rows = retry_rows
                            missing_after = required_null_counts(rows, mode)
                            if missing_after:
                                logger.warning(
                                    "required-field-null persists after one retry; save as-is source=%s mode=%s idx=%s missing=%s",
                                    config.source,
                                    mode,
                                    idx,
                                    missing_after,
                                )

                        for row in rows:
                            row_raw = row.get("raw")
                            if isinstance(row_raw, dict):
                                row_raw = {**row_raw, "routes": routes, "selected_url": selected_url}
                            else:
                                row_raw = {"routes": routes, "selected_url": selected_url}
                            row["raw"] = row_raw
                            writer.write(row)
                            written += 1

                except Exception as exc:
                    logger.exception("kakao_map crawl failed idx=%s name=%s mode=%s err=%s", idx, seed.get("name"), mode, exc)
                finally:
                    processed_seeds += 1
                    save_state_atomic(state_file, next_mode_state(state, mode, idx + 1))
                    limiter.wait()
                    time.sleep(0.35)
    finally:
        if page is not None:
            try:
                page.context.close()
            except Exception:
                pass
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        if playwright_ctx is not None:
            try:
                playwright_ctx.stop()
            except Exception:
                pass

    logger.info(
        "finished source=%s mode=%s part=%s processed_seeds=%s written=%s",
        config.source,
        mode,
        part,
        processed_seeds,
        written,
    )
