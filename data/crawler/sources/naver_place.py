from __future__ import annotations

DAYS_OF_WEEK_KO = ["월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일"]
DAYS_ABBREV_KO = ["월", "화", "수", "목", "금", "토", "일"]

def parse_operating_hours(raw_hours_string):
    structured_hours = {d: "정보 없음" for d in DAYS_OF_WEEK_KO}
    cleaned_string = (
        raw_hours_string.replace('영업 중', '')
        .replace('영업 전', '')
        .replace('라스트오더', '')
        .replace('복사', '')
        .replace('접기', '')
        .replace('영업시간 수정 제안하기', '')
        .replace('영업시간', '')
        .replace('\n', ' | ')
        .strip()
    )
    parts = [p.strip() for p in cleaned_string.split('|') if p.strip()]

    current_day = None
    if len(parts) < 8 and not any(abbrev in parts for abbrev in DAYS_ABBREV_KO):
        single_entry = ' '.join(parts).replace('매일', '').strip()
        if single_entry and single_entry != "정보 없음":
            for day in DAYS_OF_WEEK_KO:
                structured_hours[day] = single_entry
            return structured_hours

    for part in parts:
        is_day_part = False
        for i, abbrev in enumerate(DAYS_ABBREV_KO):
            if part == abbrev:
                current_day = DAYS_OF_WEEK_KO[i]
                structured_hours[current_day] = ""
                is_day_part = True
                break
        if not is_day_part and current_day:
            if structured_hours[current_day]:
                structured_hours[current_day] += f" ({part})"
            elif part != "정보 없음":
                structured_hours[current_day] = part.strip()
    for day in DAYS_OF_WEEK_KO:
        if structured_hours[day] == "":
            structured_hours[day] = "정보 없음"
    return structured_hours


import json
import os
import re
import time
from random import randint, uniform
from typing import Any, Dict, List
from urllib.parse import quote

from ..checkpoint import get_mode_cursor, load_state, next_mode_state, save_state_atomic
from ..rate_limiter import RateLimiter
from ..record_validation import required_null_counts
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
from .source_common import build_query_variants, is_noise_review_text


class BlockedBySourceError(RuntimeError):
    pass


_BLOCK_PATTERNS = (
    "비정상적인 접근",
    "자동입력",
    "접속이 제한",
    "요청이 너무 많",
    "service unavailable",
    "access denied",
    "temporarily blocked",
    "too many requests",
)


_DEFAULT_CONTEXT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)

_DEFAULT_EXTRA_HEADERS = {
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
}

_VISIT_CODE_MAP = {
    "v_breakfast": "아침",
    "v_morning": "아침",
    "v_brunch": "점심",
    "v_lunch": "점심",
    "v_dinner": "저녁",
    "v_evening": "저녁",
    "v_night": "저녁",
}


def _env_int(name: str, default: int, min_value: int, max_value: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except Exception:
        return default
    return max(min_value, min(max_value, value))


def _sleep_jitter(min_ms: int, max_ms: int) -> None:
    min_ms = max(0, int(min_ms))
    max_ms = max(min_ms, int(max_ms))
    time.sleep(uniform(min_ms, max_ms) / 1000.0)


def _backoff_seconds(attempt: int, base: float = 1.2, cap: float = 45.0) -> float:
    return min(cap, (base * (2 ** max(0, attempt))) + uniform(0.2, 1.1))


def _is_blocked_text(text: str) -> bool:
    probe = (text or "").lower()
    return any(p.lower() in probe for p in _BLOCK_PATTERNS)


def _is_blocked_html(html: str) -> bool:
    probe = (html or "").lower()
    hard_patterns = (
        "비정상적인 접근",
        "요청이 너무 많",
        "자동입력 방지문자",
        "too many requests",
        "temporarily blocked",
        "access denied",
        "service unavailable",
        "http status 429",
        "status code: 429",
    )
    return any(p.lower() in probe for p in hard_patterns)


def _console_hint_indicates_block(hints: List[str]) -> bool:
    if not hints:
        return False
    block_tokens = (
        "429",
        "403",
        "too many requests",
        "비정상적인 접근",
        "접속이 제한",
        "temporarily blocked",
    )
    for hint in hints:
        probe = str(hint or "").lower()
        if any(token in probe for token in block_tokens):
            return True
    return False


def _goto_checked(page, url: str, timeout_ms: int = 25000, referer: str | None = None) -> str:
    min_sleep_ms = _env_int("NAVER_REQ_MIN_SLEEP_MS", 800, 0, 15000)
    max_sleep_ms = _env_int("NAVER_REQ_MAX_SLEEP_MS", 2200, min_sleep_ms, 30000)
    nav_retry = _env_int("NAVER_NAV_RETRY_ATTEMPTS", 2, 1, 5)

    last_exc: Exception | None = None
    for attempt in range(nav_retry):
        _sleep_jitter(min_sleep_ms, max_sleep_ms)
        try:
            goto_kwargs: Dict[str, Any] = {
                "wait_until": "domcontentloaded",
                "timeout": timeout_ms,
            }
            if referer:
                goto_kwargs["referer"] = referer
            resp = page.goto(url, **goto_kwargs)
        except Exception as exc:
            last_exc = exc
            if attempt >= nav_retry - 1:
                break
            time.sleep(_backoff_seconds(attempt, base=0.8, cap=8.0))
            continue

        status = getattr(resp, "status", None)
        if status in {403, 429, 503}:
            raise BlockedBySourceError(f"blocked status={status} url={url}")

        current_url = str(page.url or "")
        if _is_blocked_text(current_url):
            raise BlockedBySourceError(f"blocked url={current_url}")

        html = page.content()
        title = page.title() or ""
        if _is_blocked_text(title) or _is_blocked_html(html[:20000]):
            raise BlockedBySourceError(f"blocked content title={title[:120]}")
        return html

    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"naver goto failed url={url}")


def _extract_place_id_from_text(text: str) -> str | None:
    if not text:
        return None
    patterns = [
        r"/(?:entry/)?place/(\d{7,})",
        r"\bplaceid\D{0,4}(\d{7,})\b",
        r"\bplace_id\D{0,4}(\d{7,})\b",
        r"\"(?:id|placeId|businessId)\"\s*:\s*\"?(\d{7,})\"?",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def _extract_waiting_minutes(text: str) -> int | None:
    if not text:
        return None
    lowered = str(text).lower()
    if "v_enter_immediately" in lowered or "v_enter_imm" in lowered:
        return 0
    m_within = re.search(r"\bv_within_(\d{1,3})minutes\b", lowered)
    if m_within:
        try:
            return int(m_within.group(1))
        except Exception:
            pass
    if (
        "바로 입장" in text
        or "바로입장" in text
        or "즉시 입장" in text
        or "즉시입장" in text
        or "대기 없음" in text
        or "웨이팅 없이" in text
        or "웨이팅 없음" in text
        or "예약 없이" in text
        or ("wait" in lowered and ("no" in lowered or "none" in lowered or "zero" in lowered))
    ):
        return 0

    m_range = re.search(r"(\d{1,3})\s*[~\-]\s*(\d{1,3})\s*분", text, flags=re.IGNORECASE)
    if m_range:
        try:
            a = int(m_range.group(1))
            b = int(m_range.group(2))
            if a > b:
                a, b = b, a
            return int((a + b) / 2)
        except Exception:
            pass

    patterns = [
        r"(\d{1,3})\s*분\s*(?:대기|웨이팅)",
        r"(?:대기|웨이팅)\s*(\d{1,3})\s*분",
        r"wait(?:ing)?\s*(\d{1,3})\s*min",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if not m:
            continue
        try:
            return int(m.group(1))
        except Exception:
            return None
    return None


def _extract_visit_date(text: str) -> str | None:
    if not text:
        return None
    patterns = [
        r"(20\d{2}[.\-/]\d{1,2}[.\-/]\d{1,2})",
        r"(\d{1,2}[.\-/]\d{1,2})",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1)
    return None


def _extract_visit_time(text: str) -> str | None:
    if not text:
        return None
    lowered = str(text).lower()
    for code, label in _VISIT_CODE_MAP.items():
        if code in lowered:
            return label
    keyword_patterns = [
        (r"아침에\s*방문|아침", "아침"),
        (r"점심에\s*방문|점심", "점심"),
        (r"저녁에\s*방문|저녁", "저녁"),
        (r"밤에\s*방문|야간|늦은\s*시간", "저녁"),
        (r"새벽에\s*방문|새벽", "새벽"),
        (r"\bbreakfast\b|\bmorning\b", "아침"),
        (r"\blunch\b|\bnoon\b", "점심"),
        (r"\bdinner\b|\bevening\b|\bnight\b", "저녁"),
    ]
    for pat, label in keyword_patterns:
        if re.search(pat, text, flags=re.IGNORECASE):
            return label

    patterns = [r"((?:오전|오후)\s*\d{1,2}:\d{2})", r"(\d{1,2}:\d{2})"]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1)
    return None


def _extract_visit_time_raw(text: str) -> str | None:
    if not text:
        return None
    lowered = str(text).lower()
    for code, label in _VISIT_CODE_MAP.items():
        if code in lowered:
            return f"{label}에 방문"
    raw_patterns = [
        r"((?:아침|점심|저녁|새벽|오전|오후)[^|\n]{0,24}(?:방문|이용)?)",
        r"((?:breakfast|lunch|dinner|morning|evening|night)[^|\n]{0,24})",
    ]
    for pat in raw_patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            value = str(m.group(1) or "").strip()
            if value:
                return value
    return None


def _extract_waiting_raw(text: str) -> str | None:
    if not text:
        return None
    lowered = str(text).lower()
    if "v_enter_immediately" in lowered or "v_enter_imm" in lowered:
        return "바로 입장"
    m_within = re.search(r"\bv_within_(\d{1,3})minutes\b", lowered)
    if m_within:
        return f"{m_within.group(1)}분 이내"
    raw_patterns = [
        r"(대기\s*시간[^|\n]{0,24})",
        r"(웨이팅[^|\n]{0,24})",
        r"(waiting[^|\n]{0,24})",
    ]
    for pat in raw_patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            value = str(m.group(1) or "").strip()
            if value:
                return value
    if "바로 입장" in text:
        return "바로 입장"
    if "바로입장" in text:
        return "바로입장"
    if "대기 없음" in text or "웨이팅 없음" in text:
        return "대기 없음"
    if "웨이팅 없이" in text:
        return "웨이팅 없이"
    if "예약 없이" in text:
        return "예약 없이"
    return None


def _normalize_review_text(text: Any) -> str:
    if text is None:
        return ""
    value = str(text).replace("\u200b", " ").replace("\ufeff", " ")
    value = re.sub(r"\s+", " ", value).strip()
    value = re.sub(r"\s*(?:더보기|more)\s*$", "", value, flags=re.IGNORECASE).strip()
    return value


def _is_substantive_naver_review_text(text: Any) -> bool:
    value = _normalize_review_text(text)
    if len(value) < 2:
        return False
    if is_noise_review_text(value):
        return False
    value_l = value.lower()
    if "블로그리뷰" in value_l or "블로그 리뷰" in value_l or "blog review" in value_l:
        return False
    if "blog.naver.com" in value_l or "m.blog.naver.com" in value_l:
        return False
    if re.search(r"(https?://|www\.)", value_l):
        return False
    if re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s]*)?", value_l):
        return False
    if value_l.startswith("http://") or value_l.startswith("https://"):
        return False
    if re.fullmatch(r"[a-f0-9]{12,}", value_l):
        return False
    if re.fullmatch(r"[a-z0-9_-]{12,}", value_l):
        return False
    if re.fullmatch(r"[\W_0-9]+", value):
        return False
    return True


def _collect_text_values(value: Any, depth: int = 0, max_depth: int = 3) -> List[str]:
    if depth > max_depth:
        return []
    if isinstance(value, str):
        normalized = _normalize_review_text(value)
        return [normalized] if normalized else []
    out: List[str] = []
    if isinstance(value, dict):
        for v in value.values():
            out.extend(_collect_text_values(v, depth + 1, max_depth))
    elif isinstance(value, list):
        for v in value[:30]:
            out.extend(_collect_text_values(v, depth + 1, max_depth))
    return out


def _pick_graphql_review_text(item: Dict[str, Any]) -> str:
    candidates: List[str] = []
    preferred_keys = (
        "body",
        "translatedText",
        "content",
        "contents",
        "reviewContent",
        "reviewContents",
        "reviewText",
        "text",
    )
    for key in preferred_keys:
        if key in item:
            candidates.extend(_collect_text_values(item.get(key)))

    for key, value in item.items():
        key_l = str(key).lower()
        if not any(token in key_l for token in ("review", "content", "body", "text")):
            continue
        if any(skip in key_l for skip in ("id", "url", "image", "img", "thumbnail", "code", "count", "type", "score", "rating")):
            continue
        candidates.extend(_collect_text_values(value))

    cleaned: List[str] = []
    seen = set()
    for c in candidates:
        norm = _normalize_review_text(c)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        if _is_substantive_naver_review_text(norm):
            cleaned.append(norm)
    if not cleaned:
        return ""
    cleaned.sort(key=len, reverse=True)
    return cleaned[0]


def _graphql_item_meta_text(item: Dict[str, Any]) -> str:
    parts: List[str] = []

    body = item.get("body")
    if isinstance(body, str) and body.strip():
        parts.append(body.strip())

    translated = item.get("translatedText")
    if isinstance(translated, str) and translated.strip():
        parts.append(translated.strip())

    visited = item.get("visitedDate")
    if isinstance(visited, str) and visited.strip():
        parts.append(visited.strip())

    created = item.get("created")
    if isinstance(created, str) and created.strip():
        parts.append(created.strip())

    tags = item.get("tags")
    if isinstance(tags, list):
        for t in tags:
            if isinstance(t, str) and t.strip():
                parts.append(_normalize_review_text(t))
            elif isinstance(t, dict):
                for key in ("name", "text", "label", "displayName"):
                    value = t.get(key)
                    if isinstance(value, str) and value.strip():
                        parts.append(_normalize_review_text(value))

    voted_keywords = item.get("votedKeywords")
    if isinstance(voted_keywords, list):
        for vk in voted_keywords:
            if not isinstance(vk, dict):
                continue
            for key in ("name", "displayName", "code"):
                value = vk.get(key)
                if isinstance(value, str) and value.strip():
                    parts.append(_normalize_review_text(value))

    # Collect additional metadata fields where visit/wait signals are often exposed.
    for key, value in item.items():
        key_l = str(key).lower()
        if any(token in key_l for token in ("visit", "wait", "time", "keyword", "tag", "receipt")):
            parts.extend(_collect_text_values(value, max_depth=2))

    deduped: List[str] = []
    seen = set()
    for p in parts:
        n = _normalize_review_text(p)
        if not n or n in seen:
            continue
        seen.add(n)
        deduped.append(n)
    return " | ".join(deduped)


def _extract_review_score(text: str) -> float | None:
    if not text:
        return None
    for pat in [r"(?:별점|평점)\s*([0-5](?:\.[0-9])?)", r"([0-5](?:\.[0-9])?)\s*점"]:
        m = re.search(pat, text)
        if not m:
            continue
        try:
            return float(m.group(1))
        except Exception:
            return None
    return None


def _is_plausible_place_id(value: Any) -> bool:
    s = str(value or "").strip()
    return s.isdigit() and len(s) >= 7


def _next_data(soup: Any) -> Dict[str, Any]:
    node = soup.select_one("script#__NEXT_DATA__")
    if not node or not node.string:
        return {}
    try:
        return json.loads(node.string)
    except json.JSONDecodeError:
        return {}


def _walk(obj: Any):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for x in obj:
            yield from _walk(x)


def _pick(data: Dict[str, Any], keys: List[str]) -> Any:
    keys_l = {k.lower() for k in keys}
    for node in _walk(data):
        for k, v in node.items():
            if k.lower() in keys_l and v not in (None, ""):
                return v
    return None


def _seed_url_candidates(seed: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for key in ["url", "place_url", "source_url"]:
        value = seed.get(key)
        if isinstance(value, str) and value.strip():
            out.append(value.strip())

    raw = seed.get("raw") if isinstance(seed.get("raw"), dict) else {}
    for key in ["url", "place_url", "source_url"]:
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            out.append(value.strip())

    deduped: List[str] = []
    seen = set()
    for u in out:
        if u in seen:
            continue
        seen.add(u)
        deduped.append(u)
    return deduped


def _resolve_place_id(page, seed: Dict[str, Any]) -> tuple[str, List[Dict[str, Any]]]:
    routes: List[Dict[str, Any]] = []

    for key in ("source_place_id", "place_id", "id"):
        if seed.get(key):
            pid = str(seed[key]).strip()
            if _is_plausible_place_id(pid):
                routes.append({"route": "seed_field", "field": key, "place_id": pid, "status": "ok"})
                return pid, routes
            routes.append({"route": "seed_field", "field": key, "place_id": pid, "status": "invalid"})

    for idx, seed_url in enumerate(_seed_url_candidates(seed)):
        pid = _extract_place_id_from_text(seed_url)
        routes.append({"route": f"seed_url_{idx}", "url": seed_url, "place_id": pid, "status": "ok" if pid else "miss"})
        if pid:
            return pid, routes

    query_limit = _env_int("NAVER_SEARCH_QUERY_LIMIT", 3, 1, 7)
    portal_query_limit = _env_int("NAVER_PORTAL_QUERY_LIMIT", 2, 0, 4)

    queries = build_query_variants(seed, max_items=7)
    search_templates = [
        ("map_search_p", "https://map.naver.com/p/search/{query}"),
        ("map_search_v5", "https://map.naver.com/v5/search/{query}"),
        ("map_search_mobile", "https://m.map.naver.com/search2/search.naver?query={query}"),
        ("place_list_mobile", "https://m.place.naver.com/place/list?query={query}"),
    ]

    for query in queries[:query_limit]:
        encoded_query = quote(query)
        for route_name, template in search_templates:
            route_url = template.format(query=encoded_query)
            try:
                html = _goto_checked(page, route_url, referer="https://map.naver.com/p/")
                pid = _extract_place_id_from_text(html) or _extract_place_id_from_text(page.url)
                routes.append(
                    {
                        "route": route_name,
                        "query": query,
                        "url": route_url,
                        "place_id": pid,
                        "status": "ok" if pid else "miss",
                    }
                )
                if pid:
                    return pid, routes
            except BlockedBySourceError:
                raise
            except Exception as exc:
                routes.append({"route": route_name, "query": query, "url": route_url, "status": "error", "error": type(exc).__name__})

    for query in queries[:portal_query_limit]:
        portal_queries = [
            ("portal_keyword", query),
            ("portal_site_map", f"site:map.naver.com {query}"),
            ("portal_site_mplace", f"site:m.place.naver.com {query}"),
        ]

        for route_name, q in portal_queries:
            portal_url = f"https://search.naver.com/search.naver?query={quote(q)}"
            try:
                html = _goto_checked(page, portal_url, referer="https://www.naver.com")
                pid = _extract_place_id_from_text(html) or _extract_place_id_from_text(page.url)
                routes.append(
                    {
                        "route": route_name,
                        "query": query,
                        "portal_query": q,
                        "url": portal_url,
                        "place_id": pid,
                        "status": "ok" if pid else "miss",
                    }
                )
                if pid:
                    return pid, routes
            except BlockedBySourceError:
                raise
            except Exception as exc:
                routes.append(
                    {
                        "route": route_name,
                        "query": query,
                        "portal_query": q,
                        "url": portal_url,
                        "status": "error",
                        "error": type(exc).__name__,
                    }
                )

    # ── JS DOM 기반 fallback ──
    # domcontentloaded 시점의 HTML에는 JS 렌더링된 place 링크가 없을 수 있으므로
    # place/list 페이지에서 JS evaluate로 렌더된 DOM에서 직접 추출
    name_raw = seed.get('name', '') or ''
    # 이름 변형: '점' 같은 접미사 제거 (예: 시민제과점 → 시민제과)
    name_variants = [name_raw]
    for suffix in ('점', '가게', '집'):
        if name_raw.endswith(suffix) and len(name_raw) > len(suffix) + 1:
            name_variants.append(name_raw[:-len(suffix)])
    district = seed.get('district', '') or ''
    road_addr = seed.get('road_address', '') or ''
    js_queries = []
    for nv in name_variants:
        js_queries.append(f"{nv} {district}".strip())
        if road_addr:
            js_queries.append(f"{nv} {road_addr}".strip())
    for q in js_queries:
        q = q.strip()
        if not q:
            continue
        list_url = f"https://m.place.naver.com/place/list?query={quote(q)}"
        try:
            page.goto(list_url, wait_until="domcontentloaded", timeout=12000)
            page.wait_for_timeout(1500)  # JS 렌더링 대기
            pid = page.evaluate("""
            () => {
                // 렌더된 a 태그에서 /place/{id} 패턴 추출
                const links = document.querySelectorAll('a[href*="/place/"]');
                for (const link of links) {
                    const m = link.href.match(/\\/place\\/(\\d{7,})[\\/\\?#]/);
                    if (m) return m[1];
                }
                // script 태그 내 JSON에서 추출
                const scripts = document.querySelectorAll('script');
                for (const s of scripts) {
                    const m = s.textContent.match(/"(?:id|placeId|businessId)"\\s*:\\s*"?(\\d{7,})"?/);
                    if (m) return m[1];
                }
                return null;
            }
            """)
            routes.append({
                "route": "place_list_js_eval",
                "query": q,
                "url": list_url,
                "place_id": pid,
                "status": "ok" if pid else "miss",
            })
            if pid:
                return pid, routes
        except BlockedBySourceError:
            raise
        except Exception as exc:
            routes.append({"route": "place_list_js_eval", "query": q, "url": list_url, "status": "error", "error": type(exc).__name__})

    routes.append({"route": "unresolved_place_id", "status": "miss"})
    return "", routes



def _collect_keywords_from_page(page, place_id: str) -> str | None:
    """리뷰 페이지에서 '이런 점이 좋았어요' 키워드 수집.
    /review URL로 직접 이동 후 ul.K4J9r 섹션에서 li.MHaAm 아이템 추출.
    """
    try:
        review_url = f"https://m.place.naver.com/place/{place_id}/review/visitor"
        page.goto(review_url, wait_until="domcontentloaded", timeout=10000)
        # 키워드 섹션(ul.K4J9r) 로드 대기
        try:
            page.wait_for_selector("ul.K4J9r", timeout=5000)
        except Exception:
            return None
        kw_js = """
        () => {
            const items = document.querySelectorAll('ul.K4J9r li.MHaAm');
            if (!items.length) return [];
            const result = [];
            items.forEach(item => {
                const kwEl = item.querySelector('span.t3JSf') || item.querySelector('span.sP19k');
                const cntEl = item.querySelector('span.CUoLy');
                if (!kwEl) return;
                const keyword = kwEl.innerText.trim();
                const countText = cntEl ? cntEl.innerText.replace(/[^0-9]/g, '') : '';
                const count = countText ? parseInt(countText, 10) : null;
                if (keyword) result.push({keyword, count});
            });
            return result;
        }
        """
        kw_list = page.evaluate(kw_js)
        if kw_list:
            return json.dumps(kw_list, ensure_ascii=False)
    except Exception:
        pass
    return None





def _crawl_place(page, seed: Dict[str, Any]) -> Dict[str, Any]:
    place_id, routes = _resolve_place_id(page, seed)
    unresolved_id = stable_hash(f"unresolved|{seed.get('name','')}|{seed.get('road_address','')}")[:16]

    if not place_id:
        payload: Dict[str, Any] = {
            "name": seed.get("name"), "category": seed.get("category"),
            "district": seed.get("district"), "road_address": seed.get("road_address"),
            "jibun_address": seed.get("jibun_address"), "phone": seed.get("phone"),
            "business_hours_raw": seed.get("business_hours_raw"),
            "naver_rate": seed.get("rating"), "kakao_rate": None,
            "lat": seed.get("lat"), "lng": seed.get("lng"), "waiting": None, "keyword": None,
        }
        normalized = normalize_place(payload)
        return {
            **normalized,
            "source": "naver_place", "source_place_id": unresolved_id,
            "collected_at": utc_now_iso(),
            "raw": {"seed": seed, "routes": routes, "next_data_exists": False, "url": None, "unresolved_place_id": True},
        }

    home_url = f"https://m.place.naver.com/place/{place_id}/home"
    _goto_checked(page, home_url, referer="https://map.naver.com/p/")
    try:
        page.wait_for_load_state("domcontentloaded", timeout=8000)
    except Exception:
        pass
    _sleep_jitter(700, 1500)

    from bs4 import BeautifulSoup
    soup = BeautifulSoup(page.content(), "html.parser")
    next_data = _next_data(soup)

    # 카테고리 필터링: 카페/디저트/베이커리 관련 아닌 경우 스킵
    _ALLOWED_CATEGORY_KEYWORDS = (
        "카페", "베이커리", "빵집", "디저트", "데이크아웃커피", "케이크전문"
    )

    page_category_raw = ""
    try:
        cat_node = soup.select_one("span.lnJFt")
        if cat_node:
            page_category_raw = cat_node.get_text(strip=True)
    except Exception:
        pass

    if not page_category_raw:
        page_category_raw = _pick(next_data, ["category", "bizCategory", "mainCategory"]) or seed.get("category") or ""

    if page_category_raw:
        cat_lower = str(page_category_raw).lower()
        if not any(kw in cat_lower for kw in _ALLOWED_CATEGORY_KEYWORDS):
            return None  # 카테고리 불일치 → 수집 스킵

    name = _pick(next_data, ["name", "title"]) or seed.get("name")
    category = _pick(next_data, ["category", "bizCategory", "mainCategory"]) or seed.get("category")

    road_address, jibun_address, phone = "N/A", "N/A", "N/A"
    structured_hours = {d: "정보 없음" for d in DAYS_OF_WEEK_KO}

    try:
        if page.locator("a.PkgBl").count() > 0:
            page.locator("a.PkgBl").first.click(timeout=2000)
            page.wait_for_timeout(1000)
        
        detail_list = page.locator("div.Y31Sf div.nQ7Lh")
        for i in range(detail_list.count()):
            el_text = detail_list.nth(i).inner_text()
            if "도로명" in el_text:
                road_address = el_text.replace("도로명", "").replace("복사", "").strip()
            elif "지번" in el_text:
                jibun_address = el_text.replace("지번", "").replace("복사", "").strip()
                
        if page.locator("a.nmfMK").count() > 0:
            page.locator("a.nmfMK").first.click(timeout=1000)
    except Exception:
        pass

    if road_address == "N/A":
        road_address = seed.get("road_address")
    if jibun_address == "N/A":
        jibun_address = seed.get("jibun_address")

    try:
        if page.locator(".xlx7Q").count() > 0:
            phone = page.locator(".xlx7Q").first.inner_text().strip()
    except Exception:
        pass
    if phone == "N/A":
        phone = _pick(next_data, ["phone", "telephone"]) or seed.get("phone")

    # 영업시간 펼치기 버튼 클릭 (참조 코드 방식: div.y6tNq 내 span._UCia 우선)
    try:
        page.wait_for_selector("div.y6tNq span._UCia, a.gKP9i, a:has-text('펼쳐보기')", timeout=3000)
        for hours_btn_sel in ["div.y6tNq span._UCia", "a.gKP9i", "a:has-text('펼쳐보기')"]:
            btn = page.locator(hours_btn_sel)
            if btn.count() > 0:
                btn.first.click(timeout=2000)
                page.wait_for_timeout(1000)
                break
    except Exception:
        pass

    hours_clean = "N/A"
    try:
        hours_js = """
        () => {
            const results = {};
            const rows = document.querySelectorAll('div.w9QyJ');
            rows.forEach(row => {
                // 실제 DOM: span.i8cJw (요일), div.H3ua4 (시간)
                const daySpan = row.querySelector('span.i8cJw') || row.querySelector('span');
                const timeDiv = row.querySelector('div.H3ua4');
                if (daySpan) {
                    const day = daySpan.innerText.trim();
                    const time = timeDiv ? timeDiv.innerText.trim() :
                        row.innerText.trim().replace(day, '').replace(/\n/g, ' | ').trim();
                    if (['월','화','수','목','금','토','일'].includes(day)) {
                        results[day + '요일'] = time || "정보 없음";
                    }
                }
            });
            return results;
        }
        """
        scraped_hours = page.evaluate(hours_js)
        if scraped_hours:
            for day_ko in DAYS_OF_WEEK_KO:
                if day_ko in scraped_hours and scraped_hours[day_ko] != "정보 없음":
                    structured_hours[day_ko] = scraped_hours[day_ko]
            hours_clean = "parsed_from_js"
    except Exception:
        pass

    if hours_clean == "N/A":
        # fallback to raw text if evaluate fails or no rows found
        try:
            hours_element = page.locator(".O8qbU.pSavy, div.y6tNq")
            if hours_element.count() > 0:
                hours_raw = hours_element.first.inner_text()
            else:
                hours_raw = "정보 없음"
        except Exception:
            hours_raw = "정보 없음"
        hours_clean = hours_raw.replace('\n', ' | ') if hours_raw != "정보 없음" else _pick(next_data, ["businessHours", "businessHourInfo", "openHours"]) or seed.get("business_hours_raw") or "정보 없음"
        if hours_clean and hours_clean != "정보 없음":
            structured_hours = parse_operating_hours(hours_clean)

    payload: Dict[str, Any] = {
        "name": name,
        "category": category,
        "district": seed.get("district"),
        "road_address": road_address,
        "jibun_address": jibun_address,
        "phone": phone,
        "business_hours_raw": hours_clean,
        "naver_rate": _pick(next_data, ["rating", "score", "visitorReviewScore"]) or seed.get("rating"),
        "kakao_rate": None,
        "lat": seed.get("lat"),
        "lng": seed.get("lng"),
        "waiting": None,
        "keyword": _collect_keywords_from_page(page, place_id) or seed.get("keyword"),
    }
    
    normalized = normalize_place(payload)
    for k, v in structured_hours.items():
        normalized[f"parsed_hour_{DAYS_ABBREV_KO[DAYS_OF_WEEK_KO.index(k)]}"] = v

    return {
        **normalized,
        "naver_category": page_category_raw or None,
        "source": "naver_place",
        "source_place_id": str(place_id),
        "collected_at": utc_now_iso(),
        "raw": {
            "seed": seed,
            "routes": routes,
            "next_data_exists": bool(next_data),
            "url": home_url,
        },
    }


def _seed_keyword_fallback(seed: Dict[str, Any], place_id: str) -> List[Dict[str, Any]]:
    if os.getenv("ALLOW_SEED_KEYWORD_REVIEW_FALLBACK", "0") != "1":
        return []
    raw = seed.get("raw") if isinstance(seed.get("raw"), dict) else {}
    review_keywords = raw.get("review_keywords") if isinstance(raw, dict) else None
    rows: List[Dict[str, Any]] = []
    if isinstance(review_keywords, list):
        for idx, item in enumerate(review_keywords[:20]):
            kw = str(item.get("keyword") or "").strip()
            cnt = item.get("count")
            text = f"{kw} (count={cnt})" if kw else ""
            if not text:
                continue
            rows.append(
                {
                    "source": "naver_place",
                    "source_place_id": place_id,
                    "source_review_id": stable_hash(f"{place_id}|kw|{idx}|{text}")[:24],
                    "collected_at": utc_now_iso(),
                    "review_text": text,
                    "seed_name": seed.get("name"),
                    "raw": {"kind": "seed_review_keywords"},
                }
            )
    return rows


def _open_review_tab(page) -> tuple[bool, str]:
    selectors = [
        "a:has-text('리뷰')",
        "button:has-text('리뷰')",
        "[role='tab']:has-text('리뷰')",
        "a[href*='/review']",
    ]
    for selector in selectors:
        try:
            page.click(selector, timeout=3000)
            try:
                page.wait_for_load_state("domcontentloaded", timeout=6000)
            except Exception:
                pass
            try:
                page.wait_for_selector("li", timeout=7000)
            except Exception:
                pass
            return True, selector
        except Exception:
            continue
    return False, ""


def _click_elements_by_selector(page, selector: str, max_clicks: int) -> int:
    if max_clicks <= 0:
        return 0
    clicked = 0
    idle_rounds = 0
    for _ in range(4):
        if clicked >= max_clicks:
            break
        progressed = False
        try:
            locator = page.locator(selector)
            count = locator.count()
        except Exception:
            break
        if count <= 0:
            break
        take = min(count, max_clicks - clicked)
        for idx in range(take):
            if clicked >= max_clicks:
                break
            item = locator.nth(idx)
            try:
                if not item.is_visible():
                    continue
            except Exception:
                continue
            try:
                item.scroll_into_view_if_needed(timeout=1200)
            except Exception:
                pass
            try:
                item.click(timeout=1500)
            except Exception:
                try:
                    item.click(timeout=1200, force=True)
                except Exception:
                    continue
            clicked += 1
            progressed = True
            _sleep_jitter(120, 260)
        if progressed:
            idle_rounds = 0
        else:
            idle_rounds += 1
            if idle_rounds >= 2:
                break
    return clicked


def _expand_review_content(page) -> Dict[str, int]:
    rounds = _env_int("NAVER_REVIEW_EXPAND_ROUNDS", 3, 1, 8)
    max_clicks = _env_int("NAVER_REVIEW_EXPAND_MAX_CLICKS", 40, 0, 200)
    total_clicked = 0
    load_more_clicked = 0
    detail_clicked = 0

    # First target: per-review expansion controls to get full text/metadata.
    detail_selectors = [
        "[data-pui-click-code*='rvshowmore']",
        "li button:has-text('더보기')",
        "li a:has-text('더보기')",
        "li [role='button']:has-text('더보기')",
        "li button:has-text('방문')",
        "li [role='button']:has-text('방문')",
        "li button:has-text('펼치기')",
        "li [role='button']:has-text('펼치기')",
    ]
    # Second target: list-level more button for additional visible reviews.
    load_more_selectors = [
        "button:has-text('리뷰 더보기')",
        "a:has-text('리뷰 더보기')",
        "[role='button']:has-text('리뷰 더보기')",
        "button:has-text('더보기')",
    ]

    for _ in range(rounds):
        if total_clicked >= max_clicks:
            break
        round_clicked = 0

        for selector in detail_selectors:
            if total_clicked >= max_clicks:
                break
            c = _click_elements_by_selector(page, selector, max_clicks - total_clicked)
            if c > 0:
                detail_clicked += c
                total_clicked += c
                round_clicked += c

        # Limit list-load clicks to avoid deep pagination slowdown.
        if total_clicked < max_clicks and load_more_clicked < 3:
            for selector in load_more_selectors:
                if total_clicked >= max_clicks or load_more_clicked >= 3:
                    break
                c = _click_elements_by_selector(page, selector, min(1, max_clicks - total_clicked))
                if c > 0:
                    load_more_clicked += c
                    total_clicked += c
                    round_clicked += c

        try:
            page.wait_for_load_state("networkidle", timeout=3500)
        except Exception:
            pass
        try:
            page.mouse.wheel(0, randint(700, 1200))
        except Exception:
            pass
        _sleep_jitter(250, 600)

        if round_clicked == 0:
            break

    return {
        "clicked_total": total_clicked,
        "clicked_detail": detail_clicked,
        "clicked_load_more": load_more_clicked,
    }


def _is_blog_review_block_text(text: str) -> bool:
    probe = str(text or "").lower()
    blog_markers = (
        "블로그 리뷰",
        "블로그리뷰",
        "blog review",
        "blog.naver.com",
        "m.blog.naver.com",
    )
    return any(m in probe for m in blog_markers)


def _is_visitor_review_list_item(li) -> bool:
    try:
        li_text = _normalize_review_text(li.get_text(" ", strip=True))
    except Exception:
        return False
    if not li_text:
        return False
    if _is_blog_review_block_text(li_text):
        return False

    # Blog review cards often include blog links.
    try:
        for a in li.select("a[href]"):
            href = str(a.get("href") or "").lower()
            if "blog.naver.com" in href or "m.blog.naver.com" in href:
                return False
    except Exception:
        pass

    # Keep it permissive after excluding blog blocks:
    # strict marker filtering can drop real visitor reviews and force fallback.
    return True


def _collect_visitor_texts_from_next_data(next_data: Dict[str, Any], max_items: int = 30) -> List[str]:
    out: List[str] = []
    seen = set()
    review_text_keys = {"reviewcontent", "reviewcontents", "visitoreviewtext", "body", "text", "content", "contents"}

    def walk(obj: Any, path: List[str]) -> None:
        if len(out) >= max_items:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                key_l = str(k or "").lower()
                if "blog" in key_l:
                    continue
                next_path = path + [key_l]
                in_visitor_context = any("visitorreview" in p for p in next_path)
                if isinstance(v, str):
                    if in_visitor_context and key_l in review_text_keys:
                        txt = _normalize_review_text(v)
                        if _is_substantive_naver_review_text(txt) and not _is_blog_review_block_text(txt) and txt not in seen:
                            seen.add(txt)
                            out.append(txt)
                elif isinstance(v, (dict, list)):
                    walk(v, next_path)
                    if len(out) >= max_items:
                        return
        elif isinstance(obj, list):
            for item in obj[:60]:
                walk(item, path)
                if len(out) >= max_items:
                    return

    walk(next_data, [])
    return out


def _extract_review_items_from_soup(soup, max_items: int = 30) -> List[Dict[str, Any]]:
    review_items: List[Dict[str, Any]] = []

    for li in soup.select("li"):
        if not _is_visitor_review_list_item(li):
            continue
        text_candidates: List[str] = []
        for css_selector in [
            ".pui__vn15t2",
            ".review_text",
            "[data-pui-click-code*='rv']",
            "[data-pui-click-code='rvshowmore']",
            "[class*='review'] p",
            "[class*='review'] span",
        ]:
            for node in li.select(css_selector)[:5]:
                candidate = _normalize_review_text(node.get_text(" ", strip=True))
                if _is_substantive_naver_review_text(candidate) and not _is_blog_review_block_text(candidate):
                    text_candidates.append(candidate)

        li_text = _normalize_review_text(li.get_text(" ", strip=True))
        if _is_substantive_naver_review_text(li_text) and not _is_blog_review_block_text(li_text):
            text_candidates.append(li_text)

        if not text_candidates:
            continue
        text_candidates.sort(key=len, reverse=True)
        text = text_candidates[0]

        review_items.append(
            {
                "text": text,
                "review_score": _extract_review_score(li_text),
                "visit_date": _extract_visit_date(li_text),
                "visit_time": _extract_visit_time(li_text),
                "visit_time_raw": _extract_visit_time_raw(li_text),
                "waiting_minutes": _extract_waiting_minutes(li_text or text),
                "waiting_raw": _extract_waiting_raw(li_text or text),
                "meta_text": li_text or None,
            }
        )
        if len(review_items) >= max_items:
            break

    if review_items:
        return review_items

    next_data = _next_data(soup)
    visitor_texts = _collect_visitor_texts_from_next_data(next_data, max_items=max_items)
    for txt in visitor_texts:
        review_items.append(
            {
                "text": txt,
                "review_score": _extract_review_score(txt),
                "visit_date": _extract_visit_date(txt),
                "visit_time": _extract_visit_time(txt),
                "visit_time_raw": _extract_visit_time_raw(txt),
                "waiting_minutes": _extract_waiting_minutes(txt),
                "waiting_raw": _extract_waiting_raw(txt),
                "meta_text": txt,
            }
        )
        if len(review_items) >= max_items:
            return review_items

    return review_items


def _extract_review_items_from_graphql_response(payload_text: str, max_items: int = 30) -> List[Dict[str, Any]]:
    try:
        parsed = json.loads(payload_text)
        print(f"[REVIEW_DEBUG] GQL PARSED type={type(parsed)}", flush=True)
    except Exception as e:
        print(f"[REVIEW_DEBUG] GQL JSON ERROR: {e}", flush=True)
        return []

    chunks: List[Dict[str, Any]] = []
    if isinstance(parsed, dict):
        chunks = [parsed]
    elif isinstance(parsed, list):
        chunks = [x for x in parsed if isinstance(x, dict)]
    else:
        print(f"[REVIEW_DEBUG] GQL CHUNKS EMPTY: type={type(parsed)}", flush=True)
        return []

    out: List[Dict[str, Any]] = []
    print(f"[REVIEW_DEBUG] GQL CHUNKS count={len(chunks)}", flush=True)
    for i, chunk in enumerate(chunks):
        data = chunk.get("data")
        if not isinstance(data, dict):
            print(f"[REVIEW_DEBUG] GQL CHUNK {i} no data or not dict", flush=True)
            continue
        visitor_reviews = data.get("visitorReviews")
        if not isinstance(visitor_reviews, dict):
            print(f"[REVIEW_DEBUG] GQL CHUNK {i} no visitorReviews or not dict", flush=True)
            continue
        items = visitor_reviews.get("items")
        if not isinstance(items, list):
            print(f"[REVIEW_DEBUG] GQL CHUNK {i} items is not list", flush=True)
            continue
        print(f"[REVIEW_DEBUG] GQL CHUNK {i} found items len={len(items)}", flush=True)

        for item in items:
            if not isinstance(item, dict):
                continue
            text = _pick_graphql_review_text(item)
            if not _is_substantive_naver_review_text(text):
                # fallback: 아이템 내 모든 문자열 중 가장 긴 것 시도
                import json as _json_mod
                all_strings = []
                def _deep_strings(obj, depth=0):
                    if depth > 5: return
                    if isinstance(obj, str):
                        n = _normalize_review_text(obj)
                        if len(n) >= 20 and not n.startswith('http') and '.' not in n[:20]:
                            all_strings.append(n)
                    elif isinstance(obj, dict):
                        for k, v in obj.items():
                            # 사장님 답변/답글/URL/이미지/ID/타입명 등 제외
                            if not any(s in k.lower() for s in (
                                'url','img','image','id','cursor','author','nick',
                                'reply','owner','comment','response','reaction','emoji',
                                'typename','type','code','icon','status'
                            )):
                                _deep_strings(v, depth+1)
                    elif isinstance(obj, list):
                        for v in obj[:10]:
                            _deep_strings(v, depth+1)
                _deep_strings(item)
                all_strings.sort(key=len, reverse=True)
                if all_strings:
                    text = all_strings[0]
                    print(f"[REVIEW_DEBUG] FALLBACK text={repr(text[:80])} from keys={list(item.keys())}", flush=True)
                else:
                    print(f"[REVIEW_DEBUG] DROP (no text) item keys={list(item.keys())} body={repr(item.get('body',''))[:100]}", flush=True)
                    continue
                if not _is_substantive_naver_review_text(text):
                    print(f"[REVIEW_DEBUG] DROP after fallback text={repr(text[:80])}", flush=True)
                    continue

            rating = item.get("rating")
            review_score: float | None = None
            if rating not in (None, ""):
                try:
                    review_score = float(rating)
                except Exception:
                    review_score = None

            meta_text = _graphql_item_meta_text(item)

            # ── visitCategories 구조화 파싱 ──────────────────────────────
            # 네이버 GraphQL은 방문 정보를 visitCategories 배열로 반환:
            # [{"code": "v_enter_immediately", "name": "대기 시간",
            #   "keywords": [{"code": "바로 입장", "name": "바로 입장"}]}, ...]
            _visit_cats = item.get("visitCategories") or []
            _vc_waiting_raw: str | None = None
            _vc_time_raw: str | None = None
            _vc_extra_parts: List[str] = []

            _WAIT_CODES = {"v_enter_immediately", "v_enter_imm"}
            _TIME_CODES = {"v_breakfast", "v_morning", "v_brunch", "v_lunch",
                           "v_dinner", "v_evening", "v_night"}
            _TIME_CODE_MAP = {
                "v_breakfast": "아침에 방문", "v_morning": "아침에 방문",
                "v_brunch": "점심에 방문", "v_lunch": "점심에 방문",
                "v_dinner": "저녁에 방문", "v_evening": "저녁에 방문",
                "v_night": "저녁에 방문",
            }

            if isinstance(_visit_cats, list):
                for _vc in _visit_cats:
                    if not isinstance(_vc, dict):
                        continue
                    _vc_code = str(_vc.get("code") or "").lower()
                    _vc_kws = _vc.get("keywords") or []
                    # keywords[0].name 이 실제 표시값 (예: "바로 입장", "점심에 방문")
                    _kw_name = ""
                    if isinstance(_vc_kws, list) and _vc_kws:
                        _kw_name = str(_vc_kws[0].get("name") or "").strip()

                    # 대기시간 코드 처리
                    if _vc_code in _WAIT_CODES or any(x in _vc_code for x in ("wait", "within_")):
                        _vc_waiting_raw = _kw_name or _extract_waiting_raw(_vc_code) or "바로 입장"
                    elif _vc_code.startswith("v_within_"):
                        import re as _re2
                        _m = _re2.search(r"v_within_(\d+)minutes", _vc_code)
                        _vc_waiting_raw = (f"{_m.group(1)}분 이내" if _m else None) or _kw_name
                    # 방문 시간 코드 처리
                    elif _vc_code in _TIME_CODES:
                        _vc_time_raw = _TIME_CODE_MAP.get(_vc_code) or _kw_name
                    # 그 외 모두 텍스트로 수집 (예약 여부, 목적, 동행자 등)
                    if _kw_name:
                        _vc_extra_parts.append(_kw_name)
                    elif _vc_code:
                        _vc_extra_parts.append(_vc_code)

            # visitInfo 계열 필드도 추가 수집 (구 버전 API 대응)
            _VISIT_INFO_KEYS = (
                "visitInfo", "visitInfos", "visitDetail", "visitDetails",
                "myVisitInfo", "visitedInfo", "userVisitInfo", "visitInfoGathering",
            )
            visit_extra_parts: List[str] = list(_vc_extra_parts)
            for _vi_key in _VISIT_INFO_KEYS:
                _vi = item.get(_vi_key)
                if not _vi:
                    continue
                if isinstance(_vi, list):
                    for _v in _vi:
                        visit_extra_parts.extend(_collect_text_values(_v, max_depth=3))
                else:
                    visit_extra_parts.extend(_collect_text_values(_vi, max_depth=3))
            visit_extra_text = " | ".join(visit_extra_parts) if visit_extra_parts else ""

            meta_probe = " | ".join(filter(None, [meta_text, visit_extra_text, text]))

            visited_date = str(item.get("visitedDate") or "").strip() or None
            if not visited_date:
                visited_date = _extract_visit_date(meta_probe)

            # visitCategories에서 직접 추출한 값 우선 사용, 없으면 텍스트 기반 추출
            _final_waiting_raw = _vc_waiting_raw or _extract_waiting_raw(meta_probe)
            _final_time_raw = _vc_time_raw or _extract_visit_time_raw(meta_probe)

            out.append(
                {
                    "text": text,
                    "review_score": review_score,
                    "visit_date": visited_date,
                    "visit_time": _extract_visit_time(meta_probe),
                    "visit_time_raw": _final_time_raw,
                    "waiting_minutes": _extract_waiting_minutes(meta_probe),
                    "waiting_raw": _final_waiting_raw,
                    "meta_text": meta_text or None,
                    "visit_extra_text": visit_extra_text or None,
                }
            )
            if len(out) >= max_items:
                return out
    return out


def _request_reviews_via_graphql(page, graphql_url: str, payload_text: str, referer: str) -> List[Dict[str, Any]]:
    headers = {
        "content-type": "application/json",
        "accept": "*/*",
        "origin": "https://m.place.naver.com",
        "referer": referer,
        "accept-language": _DEFAULT_EXTRA_HEADERS.get("Accept-Language", "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7"),
        "user-agent": _DEFAULT_CONTEXT_USER_AGENT,
    }
    resp = page.request.post(graphql_url, data=payload_text, headers=headers, timeout=30000)
    status = getattr(resp, "status", None)
    if status in {403, 429, 503}:
        raise BlockedBySourceError(f"blocked status={status} graphql_url={graphql_url}")
    text = resp.text()
    if _is_blocked_html(text[:20000]):
        raise BlockedBySourceError("blocked graphql response")
    return _extract_review_items_from_graphql_response(text, max_items=30)


def _crawl_reviews(page, seed: Dict[str, Any]) -> List[Dict[str, Any]]:
    place_id, routes = _resolve_place_id(page, seed)
    if not place_id:
        unresolved_id = stable_hash(f"unresolved|{seed.get('name','')}|{seed.get('road_address','')}")[:16]
        return _seed_keyword_fallback(seed, unresolved_id)

    home_url = f"https://m.place.naver.com/place/{place_id}/home"
    review_url = f"https://m.place.naver.com/place/{place_id}/review/visitor"
    try:
        _goto_checked(page, review_url, referer=home_url)
    except Exception:
        pass

    try:
        page.wait_for_selector("ul#_review_list, div[class*='place_section']", timeout=7000)
    except Exception:
        pass

    # 리뷰 아이템이 실제로 DOM에 나타날 때까지 대기 (XHR 로딩)
    try:
        page.wait_for_selector("li.EjjAW", timeout=10000)
    except Exception:
        pass


    review_keywords = []
    try:
        page.wait_for_selector("li.MHaAm", timeout=4000)
        items = page.locator("li.MHaAm")
        for i in range(items.count()):
            try:
                kw_el = items.nth(i).locator("span.sP19k")
                cnt_el = items.nth(i).locator("span.CUoLy")
                if kw_el.count() > 0 and cnt_el.count() > 0:
                    kw_text = kw_el.first.inner_text()
                    cnt_text = cnt_el.first.inner_text()
                    cnt_match = re.search(r'\d+', cnt_text)
                    cnt = int(cnt_match.group(0)) if cnt_match else 0
                    if kw_text:
                        kw_text = kw_text.strip('"').strip("'").strip()
                        review_keywords.append({"keyword": kw_text, "count": cnt})
            except Exception:
                pass
    except Exception:
        pass
        
    max_reviews = 100
    graphql_url = "https://api.place.naver.com/graphql"
    graphql_headers = {
        "content-type": "application/json",
        "accept": "*/*",
        "origin": "https://m.place.naver.com",
        "referer": review_url,
        "accept-language": "ko-KR,ko;q=0.9",
        "user-agent": _DEFAULT_CONTEXT_USER_AGENT,
    }

    # 버튼 클릭 1번으로 GraphQL POST body 캡처
    captured_body = None
    def _on_request(req):
        nonlocal captured_body
        if 'api.place.naver.com/graphql' in req.url and req.method == 'POST' and captured_body is None:
            try:
                data = req.post_data or ''
                # 리뷰 관련 GraphQL만 캡처 (getCoupons 등 무시)
                if 'isitor' in data or 'eview' in data:
                    captured_body = data
            except Exception:
                pass

    page.on('request', _on_request)

    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(1000)
    pagination_btn = None
    all_fvwqf = page.locator("a.fvwqf")
    for i in range(all_fvwqf.count()):
        b = all_fvwqf.nth(i)
        try:
            if b.evaluate("el => !el.closest('li')"):
                pagination_btn = b
                break
        except Exception:
            continue
    if pagination_btn is not None:
        try:
            pagination_btn.scroll_into_view_if_needed(timeout=3000)
            page.wait_for_timeout(300)
            pagination_btn.click(timeout=5000)
            page.wait_for_timeout(2500)
        except Exception:
            pass
    page.remove_listener('request', _on_request)

    import json as _json, copy as _copy

    def _find_page_field(obj, fields=('page', 'start', 'from', 'offset')):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in fields and isinstance(v, int):
                    return [k], v
                res = _find_page_field(v, fields)
                if res is not None:
                    return [k] + res[0], res[1]
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                res = _find_page_field(item, fields)
                if res is not None:
                    return [idx] + res[0], res[1]
        return None

    def _set_nested(obj, path, value):
        for key in path[:-1]:
            obj = obj[key]
        obj[path[-1]] = value

    graphql_records: List[Dict[str, Any]] = []
    body_json = None

    if captured_body:
        print(f"[REVIEW_DEBUG] body_preview={captured_body[:200]}", flush=True)
        try:
            body_json = _json.loads(captured_body)
        except Exception:
            body_json = None

        if body_json is not None:
            field_info = _find_page_field(body_json)

            # query 필드만 따로 추출해서 어떤 GraphQL 필드가 요청되는지 확인
            try:
                _qtext = body_json[0].get('query','') if isinstance(body_json, list) else body_json.get('query','')
                print(f"[REVIEW_DEBUG] GQL_QUERY={_qtext[:1500]}", flush=True)
            except Exception:
                print(f"[REVIEW_DEBUG] body_full={captured_body[:3000]}", flush=True)
            print(f"[REVIEW_DEBUG] field={field_info[0] if field_info else None} val={field_info[1] if field_info else None}", flush=True)
            field_path = field_info[0] if field_info else None
            current_val = field_info[1] if field_info else None
            is_offset = field_path and field_path[-1] in ('start', 'from', 'offset')
            step = 10 if is_offset else 1

            seen_texts: set = set()

            def _find_next_cursor(obj, keys=('cursor', 'nextCursor', 'endCursor', 'after')):
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        if k in keys and isinstance(v, str) and v:
                            return v
                        found = _find_next_cursor(v, keys)
                        if found:
                            return found
                elif isinstance(obj, list):
                    for item in obj:
                        found = _find_next_cursor(item, keys)
                        if found:
                            return found
                return None

            # 커서 기반 pagination: "after" 키만 업데이트
            def _set_after_cursor(obj, val):
                """body JSON에서 'after' 키를 찾아서 val로 교체"""
                if isinstance(obj, dict):
                    if 'after' in obj:
                        obj['after'] = val
                        return True
                    for v in obj.values():
                        if _set_after_cursor(v, val):
                            return True
                elif isinstance(obj, list):
                    for item in obj:
                        if _set_after_cursor(item, val):
                            return True
                return False

            next_after = None  # 다음 페이지 after cursor

            # 첫 번째 콜 시 after 콜누 제시 - 시작점부터 저음시작
            def _remove_after_cursor(obj):
                if isinstance(obj, dict):
                    if 'after' in obj:
                        obj['after'] = None
                        return True
                    for v in obj.values():
                        if _remove_after_cursor(v):
                            return True
                elif isinstance(obj, list):
                    for item in obj:
                        if _remove_after_cursor(item):
                            return True
                return False

            for _api_round in range(100):  # 최대 100번 요청 (약 1000개 리뷰)
                body_copy = _copy.deepcopy(body_json)

                # isPhotoUsed를 true로 강제 → 사진 포함 리뷰의 body 텍스트도 반환받음
                def _set_is_photo_used(obj, val=True):
                    if isinstance(obj, dict):
                        if 'isPhotoUsed' in obj:
                            obj['isPhotoUsed'] = val
                            return True
                        for v in obj.values():
                            if _set_is_photo_used(v, val):
                                return True
                    elif isinstance(obj, list):
                        for item in obj:
                            if _set_is_photo_used(item, val):
                                return True
                    return False
                _set_is_photo_used(body_copy, True)

                if next_after is not None:
                    _set_after_cursor(body_copy, next_after)
                elif _api_round == 0:
                    # 첫 번째 호출: after 커서를 제거하여 처음부터 전체 리뷰 수집
                    _remove_after_cursor(body_copy)
                elif field_path and next_val is not None:
                    _set_nested(body_copy, field_path, next_val)

                try:
                    resp = page.request.post(graphql_url, data=_json.dumps(body_copy), headers=graphql_headers, timeout=15000)
                    resp_text = resp.text()
                    if _api_round == 0:
                        print(f"[REVIEW_DEBUG] resp_preview={resp_text[:400]}", flush=True)
                    items = _extract_review_items_from_graphql_response(resp_text, max_items=50)
                    print(f"[REVIEW_DEBUG] api round={_api_round} items={len(items)}", flush=True)
                    if not items:
                        break

                    new_items = 0
                    for item in items:
                        t = item.get("text", "")
                        if t and t not in seen_texts:
                            seen_texts.add(t)
                            rid = stable_hash(f"{place_id}|gql|{t}")[:24]
                            _wt_raw = item.get("waiting_raw")
                            _tov = item.get("visit_time_raw") or item.get("visit_time")
                            _visit_details: Dict[str, Any] = {
                                "date": item.get("visit_date"),
                                "time_of_visit": _tov,
                            }
                            if _wt_raw is not None:
                                _visit_details["waiting_time"] = _wt_raw
                            graphql_records.append({
                                "source": "naver_place",
                                "source_place_id": str(place_id),
                                "source_review_id": rid,
                                "collected_at": utc_now_iso(),
                                "review_text": t,
                                "review_score": item.get("review_score"),
                                "visit_details": _visit_details,
                                "review_keywords": review_keywords,
                                "seed_name": seed.get("name"),
                                "raw": {"url": review_url, "routes": routes, "source": "graphql_direct"},
                            })
                            new_items += 1
                    print(f"[REVIEW_DEBUG] new_items={new_items} total={len(graphql_records)}", flush=True)
                    if new_items == 0:
                        break

                    # 다음 페이지: 응답 items의 마지막 cursor를 after로 사용
                    try:
                        resp_json = _json.loads(resp_text)
                        rd = resp_json[0] if isinstance(resp_json, list) else resp_json
                        resp_items = rd.get('data', {}).get('visitorReviews', {}).get('items', [])
                        if resp_items:
                            last_cursor = resp_items[-1].get('cursor')
                            if last_cursor:
                                next_after = last_cursor
                            elif field_path and next_val is not None:
                                next_val += step
                        else:
                            break
                    except Exception:
                        if field_path and next_val is not None:
                            next_val += step

                    if len(graphql_records) >= 1000:
                        break
                except Exception as api_err:
                    print(f"[REVIEW_DEBUG] api_err={api_err}", flush=True)
                    break


    print(f"[REVIEW_DEBUG] graphql_records={len(graphql_records)}", flush=True)
    if graphql_records:
        return graphql_records






    records: List[Dict[str, Any]] = []
    items = page.locator("ul#_review_list > li.EjjAW, div[class*='place_section_list_root'] li.EjjAW")
    valid_review_count = 0
    
    for i in range(items.count()):
        if valid_review_count >= max_reviews:
            break
            
        el = items.nth(i)
        current_visit_details = {}
        visit_date_str = None
        visit_day_str = None
        
        # 개별 리뷰 "펼쳐서 더보기" 클릭
        # 실제 DOM: <a class="fvwqf"><span class="TeItc">펼쳐서 더보기</span></a>
        try:
            el.evaluate("""
            el => {
                // 1순위: fvwqf 클래스 버튼 중 "펼쳐서 더보기" 텍스트
                const fvBtns = Array.from(el.querySelectorAll('a.fvwqf, button.fvwqf'));
                for (const btn of fvBtns) {
                    const txt = (btn.innerText || btn.textContent || '').trim();
                    if (txt.includes('펼쳐서 더보기') || txt.includes('더보기')) {
                        btn.click();
                        return;
                    }
                }
                // 2순위: data-pui-click-code 기반
                const coded = el.querySelector('[data-pui-click-code*="showmore"], [data-pui-click-code*="rvmore"]');
                if (coded) coded.click();
            }
            """)
            page.wait_for_timeout(200)
        except Exception:
            pass

        review_text = ""
        try:
            txt_container = el.locator("div.pui__vn15t2, div.YeSgP, span.rvPns, div[class*='review_text'], p[class*='review']")
            if txt_container.count() > 0:
                review_text = txt_container.first.inner_text().strip()
            if not review_text or len(review_text) < 5:
                review_text = el.evaluate("""
                el => {
                    const skipKeywords = ['더보기', '펼치기', '별점', '신고', '도움돼요', '리뷰'];
                    let best = '';
                    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
                    while (walker.nextNode()) {
                        const txt = walker.currentNode.nodeValue.trim();
                        if (txt.length > best.length && !skipKeywords.some(k => txt === k)) {
                            best = txt;
                        }
                    }
                    return best;
                }
                """) or ""
            review_text = re.sub(r'\s*더보기\s*$', '', review_text).strip()
            review_text = re.sub(r'\s*펼쳐보기\s*$', '', review_text).strip()
        except Exception:
            pass
            
        score = 0
        try:
            score_el = el.locator("div[class*='score_area'] em, div.hS_OT > em")
            if score_el.count() > 0:
                score_label = score_el.first.get_attribute("aria-label") or ""
                sm = re.search(r'(\d+)점', score_label)
                if sm:
                    score = int(sm.group(1))
        except Exception:
            pass
            
        try:
            date_cont = el.locator("span.pui__gfuUIT, div.pui__wQG7R0")
            if date_cont.count() > 0:
                blind_span = date_cont.first.locator("span.pui__blind").last
                full_date = blind_span.inner_text().strip()
                m = re.search(r'(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일\s*(\w{1,3}요일)', full_date)
                if m:
                    visit_date_str = f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"
                    visit_day_str = m.group(4)
        except Exception:
            pass
            
        try:
            detail_cont = el.locator("div[class*='pui__-0Ter1'], a[class*='pui__uqSlGl']")
            if detail_cont.count() > 0:
                detail_els = detail_cont.first.locator("a > span.pui__V8F9nN")
                detail_list = []
                for j in range(detail_els.count()):
                    txt = detail_els.nth(j).inner_text().strip()
                    if txt:
                        if txt.startswith("대기 시간"):
                            detail_list.append(txt.replace("대기 시간", "").strip())
                        else:
                            detail_list.append(txt)
                if detail_list:
                    current_visit_details = {
                        "time_of_visit": detail_list[0] if len(detail_list) > 0 else None,
                        "reservation_status": detail_list[1] if len(detail_list) > 1 else None,
                        "waiting_time": detail_list[2] if len(detail_list) > 2 else None,
                        "purpose_1": detail_list[3] if len(detail_list) > 3 else None,
                        "visitor_type_1": detail_list[4] if len(detail_list) > 4 else None,
                    }
        except Exception:
            pass
            
        if review_text and len(review_text) > 5:
            current_visit_details["date"] = visit_date_str
            current_visit_details["day"] = visit_day_str
            
            review_id = stable_hash(f"{place_id}|{i}|{review_text}")[:24]
            records.append({
                "source": "naver_place",
                "source_place_id": str(place_id),
                "source_review_id": review_id,
                "collected_at": utc_now_iso(),
                "review_text": review_text,
                "review_score": score,
                "visit_details": current_visit_details,
                "review_keywords": review_keywords,
                "seed_name": seed.get("name"),
                "raw": {
                    "url": review_url,
                    "routes": routes,
                },
            })
            valid_review_count += 1
            
    if not records:
        records = _seed_keyword_fallback(seed, str(place_id))
        
    return records


def _search_result_row(page, seed: Dict[str, Any]) -> Dict[str, Any]:
    place_id, routes = _resolve_place_id(page, seed)
    query = " ".join(
        x for x in [str(seed.get("district") or ""), str(seed.get("name") or ""), str(seed.get("road_address") or "")] if x
    ).strip()
    if not place_id:
        place_id = stable_hash(f"unresolved|{seed.get('name','')}|{seed.get('road_address','')}")[:16]
    return {
        "source": "naver_place",
        "source_place_id": str(place_id),
        "collected_at": utc_now_iso(),
        "query": query,
        "routes": routes,
    }


def _persist_context_state(context, storage_path: str) -> None:
    try:
        context.storage_state(path=storage_path)
    except Exception:
        pass


def _new_context_and_page(browser, data_root: str):
    storage_path = os.path.join(data_root, "state", "naver_storage_state.json")
    kwargs: Dict[str, Any] = {
        "user_agent": os.getenv("NAVER_USER_AGENT", _DEFAULT_CONTEXT_USER_AGENT),
        "extra_http_headers": dict(_DEFAULT_EXTRA_HEADERS),
        "locale": "ko-KR",
        "timezone_id": "Asia/Seoul",
        "viewport": {"width": 1366, "height": 768},
    }
    if os.path.exists(storage_path):
        kwargs["storage_state"] = storage_path

    context = browser.new_context(**kwargs)
    context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
    page = context.new_page()
    page.set_default_timeout(_env_int("NAVER_PAGE_DEFAULT_TIMEOUT_MS", 30000, 5000, 120000))
    page.set_extra_http_headers(dict(_DEFAULT_EXTRA_HEADERS))
    return context, page, storage_path


def _state_with_meta(state: Dict[str, Any], mode: str, cursor: int, blocked_until_epoch: int, block_strikes: int) -> Dict[str, Any]:
    merged: Dict[str, Any] = dict(state) if isinstance(state, dict) else {}
    merged.update(next_mode_state(state, mode, cursor))

    if blocked_until_epoch > 0:
        merged["naver_blocked_until_epoch"] = int(blocked_until_epoch)
    else:
        merged.pop("naver_blocked_until_epoch", None)

    if block_strikes > 0:
        merged["naver_block_strikes"] = int(block_strikes)
    else:
        merged.pop("naver_block_strikes", None)

    return merged


def _remaining_block_seconds(state: Dict[str, Any]) -> int:
    try:
        until_epoch = int((state or {}).get("naver_blocked_until_epoch") or 0)
    except Exception:
        until_epoch = 0
    now_epoch = int(time.time())
    return max(0, until_epoch - now_epoch)


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    if mode not in {"place", "review", "search_result"}:
        raise ValueError("Unsupported mode for naver_place: use place/review/search_result")

    seed_path = os.path.join(config.data_root, "seed", "seed_places.jsonl")
    seeds = load_seed_jsonl(seed_path)
    part_seeds = filter_seeds_for_part(seeds, part)

    # GCS에 이미 수집된 source_place_id 로드 → 스킵용
    _gcs_skip_ids: set[str] = set()
    _gcs_skip_enabled = os.getenv("GCP_SKIP_EXISTING", "0") == "1"
    if _gcs_skip_enabled and config.gcp_upload:
        try:
            from google.cloud import storage as _gcs
            _client = _gcs.Client()
            _bucket = _client.bucket(os.getenv("GCP_GCS_BUCKET", ""))
            _prefix = f"{os.getenv('GCP_GCS_PREFIX', 'raw_data')}/raw/naver_place/part={part}/"
            for _blob in _bucket.list_blobs(prefix=_prefix):
                if not _blob.name.endswith(f"{mode}.jsonl"):
                    continue
                try:
                    _text = _blob.download_as_text(encoding="utf-8")
                    for _line in _text.splitlines():
                        _line = _line.strip()
                        if _line:
                            import json as _json
                            _d = _json.loads(_line)
                            _pid = _d.get("source_place_id")
                            if _pid:
                                _gcs_skip_ids.add(str(_pid))
                except Exception:
                    pass
            logger.info("gcs_skip loaded existing_ids=%s mode=%s part=%s", len(_gcs_skip_ids), mode, part)
        except Exception as _e:
            logger.warning("gcs_skip load failed: %s", _e)


    out_dir = output_dir(config.data_root, config.source, part, config.dt)
    os.makedirs(out_dir, exist_ok=True)

    state_file = state_path(config.data_root, config.source, part)
    state = load_state(state_file)
    cursor = get_mode_cursor(state, mode)

    remaining_block = _remaining_block_seconds(state)
    if remaining_block > 0:
        logger.warning(
            "naver_place cooldown active; skip this run mode=%s part=%s remaining_sec=%s cursor=%s",
            mode,
            part,
            remaining_block,
            cursor,
        )
        return

    limiter = RateLimiter(base_ms=config.sleep_base_ms)
    browser_headless = not config.headful
    block_cooldown_sec = int(os.getenv("NAVER_BLOCK_COOLDOWN_SEC", "180"))
    block_cooldown_step_sec = int(os.getenv("NAVER_BLOCK_COOLDOWN_STEP_SEC", "120"))
    block_retry_limit = int(os.getenv("NAVER_BLOCK_RETRY_LIMIT", "3"))
    per_seed_retry_limit = int(os.getenv("NAVER_SEED_RETRY_LIMIT", "1"))
    sleep_on_block = os.getenv("NAVER_BLOCK_SLEEP_IN_PROCESS", "0") == "1"
    required_null_retry_enabled = os.getenv("REQUIRED_NULL_RETRY_ON_NULL", "0") == "1"

    processed_rows = 0
    processed_seeds = 0
    block_events = int(state.get("naver_block_strikes") or 0) if isinstance(state, dict) else 0
    blocked_until_epoch = 0
    abort_reason = None

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=browser_headless)
        context, page, storage_path = _new_context_and_page(browser, config.data_root)

        filename = {
            "place": "place.jsonl",
            "review": "review.jsonl",
            "search_result": "search_result.jsonl",
        }[mode]

        with JsonlWriter(os.path.join(out_dir, filename)) as writer:
            for idx in range(cursor, len(part_seeds)):
                if config.max_items is not None and processed_seeds >= config.max_items:
                    break
                seed = part_seeds[idx]
                success = False

                # GCS 스킵: 이미 수집된 가게면 건너뜀
                if _gcs_skip_ids:
                    _seed_pid = str(seed.get("source_place_id") or seed.get("place_id") or "").strip()
                    if _seed_pid and _seed_pid in _gcs_skip_ids:
                        logger.info("gcs_skip skipped idx=%s name=%s", idx, seed.get("name"))
                        save_state_atomic(state_file, _state_with_meta(state, mode, idx + 1, blocked_until_epoch=0, block_strikes=0))
                        processed_seeds += 1
                        continue
                    
                required_null_retry_used = False

                for attempt in range(per_seed_retry_limit + 1):
                    try:
                        rows: List[Dict[str, Any]]
                        if mode == "place":
                            _place_result = _crawl_place(page, seed)
                            if _place_result is None:
                                logger.info("category_skip idx=%s name=%s", idx, seed.get("name"))
                                success = True
                                break
                            rows = [_place_result]
                        elif mode == "review":
                            rows = _crawl_reviews(page, seed)
                        else:
                            rows = [_search_result_row(page, seed)]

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
                            retry_rows = rows
                            try:
                                try:
                                    context.close()
                                except Exception:
                                    pass
                                context, page, storage_path = _new_context_and_page(browser, config.data_root)
                                if mode == "place":
                                    _retry_result = _crawl_place(page, seed)
                                    retry_rows = [_retry_result] if _retry_result is not None else rows
                                elif mode == "review":
                                    retry_rows = _crawl_reviews(page, seed)
                                else:
                                    retry_rows = [_search_result_row(page, seed)]
                            except Exception as retry_exc:
                                logger.warning(
                                    "required-field-null retry failed; keep original rows source=%s mode=%s idx=%s err=%s",
                                    config.source,
                                    mode,
                                    idx,
                                    retry_exc,
                                )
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
                            writer.write(row)
                            processed_rows += 1
                        success = True
                        break
                    except BlockedBySourceError as exc:
                        block_events += 1
                        cooldown = block_cooldown_sec + (max(0, block_events - 1) * block_cooldown_step_sec) + randint(0, 30)
                        blocked_until_epoch = int(time.time()) + cooldown

                        save_state_atomic(
                            state_file,
                            _state_with_meta(state, mode, idx, blocked_until_epoch=blocked_until_epoch, block_strikes=block_events),
                        )

                        logger.warning(
                            "naver_place blocked idx=%s name=%s mode=%s attempt=%s/%s cooldown_sec=%s reason=%s",
                            idx,
                            seed.get("name"),
                            mode,
                            attempt + 1,
                            per_seed_retry_limit + 1,
                            cooldown,
                            exc,
                        )

                        # Default policy: do not sleep here. End this source run fast and let run-all continue with other sources.
                        if not sleep_on_block:
                            abort_reason = f"blocked_cooldown_sec={cooldown}"
                            break

                        try:
                            context.close()
                        except Exception:
                            pass
                        context, page, storage_path = _new_context_and_page(browser, config.data_root)
                        time.sleep(cooldown)
                        if block_events >= block_retry_limit:
                            abort_reason = f"blocked_too_many_times({block_events})"
                            break
                    except Exception as exc:
                        if attempt < per_seed_retry_limit:
                            retry_wait = _backoff_seconds(attempt, base=1.5, cap=30.0)
                            logger.warning(
                                "naver_place transient error idx=%s name=%s mode=%s attempt=%s/%s retry_in=%.1fs err=%s",
                                idx,
                                seed.get("name"),
                                mode,
                                attempt + 1,
                                per_seed_retry_limit + 1,
                                retry_wait,
                                exc,
                            )
                            try:
                                context.close()
                            except Exception:
                                pass
                            context, page, storage_path = _new_context_and_page(browser, config.data_root)
                            time.sleep(retry_wait)
                            continue

                        save_state_atomic(
                            state_file,
                            _state_with_meta(state, mode, idx, blocked_until_epoch=blocked_until_epoch, block_strikes=block_events),
                        )
                        abort_reason = f"crawl_error idx={idx} mode={mode} err={exc}"
                        logger.exception(
                            "naver_place crawl failed with cursor protected idx=%s name=%s mode=%s err=%s",
                            idx,
                            seed.get("name"),
                            mode,
                            exc,
                        )
                        break

                if abort_reason:
                    break

                if success:
                    processed_seeds += 1
                    block_events = 0
                    blocked_until_epoch = 0
                    save_state_atomic(
                        state_file,
                        _state_with_meta(state, mode, idx + 1, blocked_until_epoch=0, block_strikes=0),
                    )
                    _persist_context_state(context, storage_path)
                    limiter.wait()
                    _sleep_jitter(
                        _env_int("NAVER_SEED_EXTRA_SLEEP_MIN_MS", 600, 0, 20000),
                        _env_int("NAVER_SEED_EXTRA_SLEEP_MAX_MS", 1800, 0, 30000),
                    )
                else:
                    save_state_atomic(
                        state_file,
                        _state_with_meta(
                            state,
                            mode,
                            idx,
                            blocked_until_epoch=blocked_until_epoch,
                            block_strikes=block_events,
                        ),
                    )
                    abort_reason = abort_reason or "seed_not_completed"
                    break

        context.close()
        browser.close()

    if abort_reason:
        logger.warning(
            "stopped source=%s mode=%s part=%s processed_rows=%s processed_seeds=%s reason=%s",
            config.source,
            mode,
            part,
            processed_rows,
            processed_seeds,
            abort_reason,
        )
        return

    logger.info(
        "finished source=%s mode=%s part=%s processed_rows=%s processed_seeds=%s",
        config.source,
        mode,
        part,
        processed_rows,
        processed_seeds,
    )


