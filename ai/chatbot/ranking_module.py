from __future__ import annotations

import math
import re
from math import log10
from typing import Any, Dict, List, Tuple, Optional, Set

from schemas import LocationFilter, TransportMode
from ranking_utils import (
    haversine_distance_km,
    estimate_walk_time_minutes,
    estimate_transit_time_minutes,
    _safe_rating,
    _safe_int,
    _safe_float,
    _clamp,
    _get_review_stats,
    _extract_menu_match_stats,
    _parse_review_keywords_raw,
    _parse_waiting_time_minutes,
    _parse_opening_time_minutes,
    _recommended_arrival_time,
    _get_keywords,
)

from location_module import (
    find_nearest_subway_station,
    get_subway_stations,
)

MAX_WALK_MINUTES = 20
MAX_WALK_FROM_STATION_MIN = 20
MAX_TRANSIT_DISTANCE_KM = 20

OPENRUN_MIN_WAIT_MINUTES = 15
OPENRUN_STRONG_WAIT_MINUTES = 30
OPENRUN_EARLY_OPEN_THRESHOLD = 10 * 60
OPENRUN_POPULARITY_THRESHOLD = 6.5
OPENRUN_MIN_REVIEW_COUNT = 80
MAX_OPENRUN_BUFFER_MINUTES = 40

KNOWN_FLAGSHIP_NAMES: List[str] = [
    "성심당",
    "정인구팥빵",
    "콜드버터베이크샵",
    "구오베이크샵",
    "데아로즈",
    "대전사람 수부씨",
    "몽심",
]


def _to_int(value: Any, default: int = 0) -> int:
    return _safe_int(value, default)


def _to_float(value: Any, default: float = 0.0) -> float:
    return _safe_float(value, default)


def _minutes_to_hhmm(minutes: Optional[int]) -> Optional[str]:
    if minutes is None:
        return None
    hh = minutes // 60
    mm = minutes % 60
    return f"{hh:02d}:{mm:02d}"


def _normalize_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _normalize_bakery_name(name: Any) -> str:
    text = _normalize_text(name)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text


def _has_business_hours(bakery: Dict[str, Any]) -> bool:
    candidate_keys = [
        "businessHours",
        "business_hours",
        "business_hours_raw",
        "today_business_hours",
        "opening_hours",
        "businesshours",
    ]

    for key in candidate_keys:
        value = bakery.get(key)
        if value is None:
            continue

        if isinstance(value, str):
            if value.strip() and value.strip() not in {"-", "N/A"}:
                return True
        elif isinstance(value, list):
            if len(value) > 0:
                return True
        elif isinstance(value, dict):
            if len(value) > 0:
                return True
        else:
            return True

    return False


def _deduplicate_bakeries_by_name_prefer_business_hours(
    bakeries: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    ordered_keys: List[str] = []

    for bakery in bakeries:
        raw_name = bakery.get("name") or bakery.get("slug_en") or ""
        norm_name = _normalize_bakery_name(raw_name)

        if not norm_name:
            norm_name = f"__unknown__{id(bakery)}"

        if norm_name not in grouped:
            grouped[norm_name] = []
            ordered_keys.append(norm_name)

        grouped[norm_name].append(bakery)

    deduped: List[Dict[str, Any]] = []

    for norm_name in ordered_keys:
        same_name_items = grouped[norm_name]
        preferred = None

        for item in same_name_items:
            if _has_business_hours(item):
                preferred = item
                break

        if preferred is None:
            preferred = same_name_items[0]

        deduped.append(preferred)

    return deduped


def _build_keyword_count_map_from_bakery(bakery: Dict[str, Any]) -> Tuple[int, Dict[str, int]]:
    """
    변경된 스냅샷 구조를 기준으로 키워드 통계를 만든다.

    우선순위:
    1) keyword_details.keyword_stats[pos_count]  — 가장 정확한 메뉴별 언급수
    2) keywords/final_keywords 목록              — 키워드 존재 여부만 (count=1)
    3) review_keywords (네이버 스타일 문장)
       - keyword_stats 없으면 count 그대로 사용
       - 문장 안에서 이미 kw_counts에 있는 키워드 부분매칭으로 언급수 보강
    """
    total = 0
    kw_counts: Dict[str, int] = {}

    final_keywords, kw_stats = _get_keywords(bakery)

    # 1) keyword_details.keyword_stats
    if isinstance(kw_stats, dict) and kw_stats:
        for kw, stat in kw_stats.items():
            kw_name = str(kw or "").strip().strip('"')
            if not kw_name:
                continue
            cnt = _to_int((stat or {}).get("pos_count"), 0)
            if cnt <= 0:
                cnt = 1
            kw_counts[kw_name] = kw_counts.get(kw_name, 0) + cnt
            total += cnt

    # 2) final_keywords fallback
    if not kw_counts and final_keywords:
        for kw in final_keywords:
            kw_name = str(kw or "").strip().strip('"')
            if not kw_name:
                continue
            kw_counts[kw_name] = kw_counts.get(kw_name, 0) + 1
            total += 1

    # 3) review_keywords
    review_kws = _parse_review_keywords_raw(bakery)

    if not kw_counts and review_kws:
        # 3a) keyword_stats 없는 매장: review_keywords count 그대로 사용
        for rk in review_kws:
            kw = str((rk or {}).get("keyword") or "").strip().strip('"')
            cnt = _to_int((rk or {}).get("count"), 0)
            if not kw:
                continue
            if cnt <= 0:
                cnt = 1
            kw_counts[kw] = kw_counts.get(kw, 0) + cnt
            total += cnt

    # 3b) review_keywords 문장 부분매칭으로 기존 키워드 언급수 보강
    #     예) "소금빵이 맛있어요" count=50, kw_counts에 "소금빵" 있으면
    #         kw_counts["소금빵"] += 50//2 = 25
    if review_kws and kw_counts:
        for rk in review_kws:
            sentence = str((rk or {}).get("keyword") or "").strip()
            cnt = _to_int((rk or {}).get("count"), 0)
            if not sentence or cnt <= 0:
                continue
            for kw_name in list(kw_counts.keys()):
                if sentence == kw_name:
                    continue
                if kw_name in sentence:
                    boost = max(1, cnt // 2)
                    kw_counts[kw_name] = kw_counts.get(kw_name, 0) + boost
                    total += boost

    return total, kw_counts
    """
    변경된 스냅샷 구조를 기준으로 키워드 통계를 만든다.

    우선순위:
    1) keyword_details.keyword_stats[pos_count]  — 가장 정확한 메뉴별 언급수
    2) keywords/final_keywords 목록              — 키워드 존재 여부만 (count=1)
    3) review_keywords (네이버 스타일 문장)        — 항상 시도, 문장 안에서 메뉴 키워드 부분매칭

    keyword_stats가 비어 있는 매장이 많으므로
    review_keywords는 1)과 병합(중복 합산)하지 않고
    keyword_stats가 없을 때만 count를 채우는 용도로 사용한다.
    단, 부분매칭으로 추출한 메뉴 키워드는 항상 추가한다.
    """
    total = 0
    kw_counts: Dict[str, int] = {}

    final_keywords, kw_stats = _get_keywords(bakery)

    # 1) keyword_details.keyword_stats — ratio와 pos_count 모두 활용
    if isinstance(kw_stats, dict) and kw_stats:
        for kw, stat in kw_stats.items():
            kw_name = str(kw or "").strip().strip('"')
            if not kw_name:
                continue
            cnt = _to_int((stat or {}).get("pos_count"), 0)
            if cnt <= 0:
                cnt = 1
            kw_counts[kw_name] = kw_counts.get(kw_name, 0) + cnt
            total += cnt

    # 2) final_keywords만 있을 때 fallback
    if not kw_counts and final_keywords:
        for kw in final_keywords:
            kw_name = str(kw or "").strip().strip('"')
            if not kw_name:
                continue
            kw_counts[kw_name] = kw_counts.get(kw_name, 0) + 1
            total += 1

    # 3) review_keywords — 두 가지 방식으로 활용
    #    a) keyword_stats가 완전히 비어 있으면 review_keywords의 count 그대로 사용
    #    b) review_keywords 문장 안에서 메뉴 키워드 부분매칭 → 언급수 보강
    review_kws = _parse_review_keywords_raw(bakery)

    if not kw_counts and review_kws:
        # 3a) keyword_stats 없는 매장: review_keywords count 그대로 사용
        for rk in review_kws:
            kw = str((rk or {}).get("keyword") or "").strip().strip('"')
            cnt = _to_int((rk or {}).get("count"), 0)
            if not kw:
                continue
            if cnt <= 0:
                cnt = 1
            kw_counts[kw] = kw_counts.get(kw, 0) + cnt
            total += cnt

    # 3b) review_keywords 문장 안 부분매칭으로 메뉴 키워드 언급수 보강
    #     예) "소금빵이 맛있어요" count=50 → kw_counts["소금빵"] += 50
    #     이렇게 하면 keyword_stats가 없어도 review_keywords에서 메뉴 신호를 얻는다.
    if review_kws:
        for rk in review_kws:
            sentence = str((rk or {}).get("keyword") or "").strip()
            cnt = _to_int((rk or {}).get("count"), 0)
            if not sentence or cnt <= 0:
                continue
            for kw_name in list(kw_counts.keys()):
                # 이미 exact key로 있는 경우는 스킵 (중복 방지)
                if sentence == kw_name:
                    continue
                if kw_name in sentence:
                    # 부분매칭 가중치: review count의 절반 (중복 과장 방지)
                    boost = max(1, cnt // 2)
                    kw_counts[kw_name] = kw_counts.get(kw_name, 0) + boost
                    total += boost

    return total, kw_counts


def build_review_stats_cache(bakeries: List[Dict[str, Any]]) -> Dict[str, Tuple[int, Dict[str, int]]]:
    """
    이름 기준으로 (총 언급량, 키워드별 카운트) 캐시 생성.

    예전 review_keywords-only 구조가 아니라
    keywords / keyword_details.keyword_stats / final_keywords 를 우선 사용한다.
    """
    cache: Dict[str, Tuple[int, Dict[str, int]]] = {}

    for b in bakeries:
        name = b.get("name") or b.get("slug_en")
        if not name:
            continue

        total, kw_counts = _build_keyword_count_map_from_bakery(b)
        cache[name] = (total, kw_counts)

    return cache


def _parse_rating(bakery: Dict[str, Any]) -> float:
    return _safe_rating(bakery)


def compute_popularity_score(
    bakery: Dict[str, Any],
    review_stats_cache: Dict[str, Tuple[int, Dict[str, int]]],
) -> float:
    """
    인기도 점수:
    - 평점
    - 키워드 언급 총량(리뷰 수 대용)
    """
    name = bakery.get("name") or bakery.get("slug_en") or ""
    rating = _parse_rating(bakery)
    total_reviews, _ = review_stats_cache.get(name, (0, {}))

    rating_norm = (rating / 5.0) if rating > 0 else 0.5
    max_reviews = 50000.0
    review_norm = log10(total_reviews + 1) / log10(max_reviews + 1)

    popularity = 0.60 * rating_norm + 0.40 * review_norm
    return popularity * 10.0


def extract_menu_keywords(query: str, menu_keyword_set: Set[str]) -> List[str]:
    found: List[str] = []
    for kw in menu_keyword_set:
        if kw in query and kw not in found:
            found.append(kw)
    return found


def detect_flagship_tour_intent(
    query: str,
    menu_keywords: List[str],
) -> Dict[str, Any]:
    q = query.replace(" ", "")
    is_flagship = False

    if any(token in q for token in ["빵지순례", "성지순례", "대표빵집", "대전대표", "대전핫플", "빵투어"]):
        is_flagship = True
    if "코스추천" in q or "코스짜줘" in q:
        is_flagship = True

    return {
        "is_flagship_tour": is_flagship,
        "has_menu_focus": len(menu_keywords) > 0,
    }


def generate_search_queries(
    user_query: str,
    menu_keywords: List[str],
    loc_filter: LocationFilter,
    intent_flags: Dict[str, Any],
) -> List[str]:
    queries: List[str] = [user_query]

    loc_city = (
        getattr(loc_filter, "city", None)
        or getattr(loc_filter, "city_name", None)
        or getattr(loc_filter, "region_city", None)
    )
    loc_district = (
        getattr(loc_filter, "district", None)
        or getattr(loc_filter, "district_name", None)
        or getattr(loc_filter, "region_district", None)
    )
    loc_dong = (
        getattr(loc_filter, "dong", None)
        or getattr(loc_filter, "dong_name", None)
        or getattr(loc_filter, "region_dong", None)
    )

    loc_parts: List[str] = []
    if loc_city:
        loc_parts.append(str(loc_city))
    if loc_district:
        loc_parts.append(str(loc_district))
    if loc_dong:
        loc_parts.append(str(loc_dong))

    loc_prefix = " ".join(loc_parts) if loc_parts else ""

    if loc_prefix:
        queries.append(f"{loc_prefix} 유명한 빵집 베이커리")
        if menu_keywords:
            queries.append(f"{loc_prefix} {' '.join(menu_keywords)} 맛집 빵집 베이커리")

    if menu_keywords:
        mk_text = " ".join(menu_keywords)
        queries.append(f"{mk_text} 맛집 빵집 베이커리")
        queries.append(f"{mk_text} 전문 유명 빵집")

    if intent_flags.get("is_flagship_tour"):
        if loc_prefix:
            queries.append(f"{loc_prefix} 대표 빵집 베이커리")
            queries.append(f"{loc_prefix} 빵지순례 코스 빵집")
        else:
            queries.append("대전 대표 빵집 베이커리")
            queries.append("대전 빵지순례 코스 빵집")

    seen = set()
    deduped: List[str] = []
    for q in queries:
        if q and q not in seen:
            seen.add(q)
            deduped.append(q)

    return deduped


def is_within_walk_limit(distance_km: float, max_minutes: float) -> bool:
    walk_time = estimate_walk_time_minutes(distance_km)
    return walk_time <= max_minutes


def filter_bakeries_by_transport(
    bakeries: List[Dict[str, Any]],
    user_lat: Optional[float],
    user_lon: Optional[float],
    transport_mode: TransportMode,
) -> List[Dict[str, Any]]:
    if user_lat is None or user_lon is None:
        return bakeries

    filtered: List[Dict[str, Any]] = []

    for b in bakeries:
        raw_lat = b.get("lat") or b.get("latitude")
        raw_lon = b.get("lon") or b.get("longitude")

        if raw_lat in (None, "", 0, "0") or raw_lon in (None, "", 0, "0"):
            continue

        try:
            blat = float(raw_lat)
            blon = float(raw_lon)
        except Exception:
            continue

        dist_km = haversine_distance_km(user_lat, user_lon, blat, blon)

        if transport_mode == TransportMode.WALK:
            if is_within_walk_limit(dist_km, MAX_WALK_MINUTES):
                filtered.append(b)
        elif transport_mode in (TransportMode.BUS, TransportMode.SUBWAY, TransportMode.TRANSIT_MIXED):
            if dist_km <= MAX_TRANSIT_DISTANCE_KM:
                filtered.append(b)
        else:
            filtered.append(b)

    return filtered


def filter_bakeries_by_subway_station_access(
    bakeries: List[Dict[str, Any]],
    max_walk_min: float = MAX_WALK_FROM_STATION_MIN,
) -> List[Dict[str, Any]]:
    filtered: List[Dict[str, Any]] = []

    for b in bakeries:
        lat = b.get("latitude")
        lon = b.get("longitude")
        if lat in (None, "", 0, "0") or lon in (None, "", 0, "0"):
            continue

        try:
            blat = float(lat)
            blon = float(lon)
        except (TypeError, ValueError):
            continue

        station_name, s_lat, s_lon = find_nearest_subway_station(blat, blon)
        if not station_name or s_lat is None or s_lon is None:
            continue

        dist_km = haversine_distance_km(blat, blon, s_lat, s_lon)
        walk_min = estimate_walk_time_minutes(dist_km)

        if walk_min <= max_walk_min:
            b["_nearest_subway_station"] = station_name
            b["_nearest_subway_walk_min"] = round(walk_min)
            filtered.append(b)

    return filtered


def _compute_openrun_score(
    popularity: float,
    total_reviews: int,
    waiting_minutes: Optional[int],
    opening_minutes: Optional[int],
    menu_count: int,
    menu_ratio: float,
) -> float:
    score = 0.0

    pop_norm = _clamp(popularity / 10.0, 0.0, 1.0)
    review_norm = log10(total_reviews + 1) / log10(50000 + 1)
    wait_norm = 0.0
    open_bonus = 0.0
    menu_bonus = 0.0

    if waiting_minutes is not None:
        wait_norm = _clamp(waiting_minutes / 60.0, 0.0, 1.0)

    if opening_minutes is not None and opening_minutes <= OPENRUN_EARLY_OPEN_THRESHOLD:
        open_bonus = _clamp((OPENRUN_EARLY_OPEN_THRESHOLD - opening_minutes) / 120.0, 0.0, 1.0)

    if menu_count > 0:
        menu_bonus = _clamp((log10(menu_count + 1) / 3.0) + menu_ratio, 0.0, 1.0)

    score = (
        0.40 * wait_norm
        + 0.25 * pop_norm
        + 0.15 * review_norm
        + 0.10 * open_bonus
        + 0.10 * menu_bonus
    )

    return score * 10.0


def _is_openrun_candidate(
    popularity: float,
    total_reviews: int,
    waiting_minutes: Optional[int],
    opening_minutes: Optional[int],
) -> bool:
    if waiting_minutes is None:
        return False

    if waiting_minutes < OPENRUN_MIN_WAIT_MINUTES:
        return False

    if total_reviews < OPENRUN_MIN_REVIEW_COUNT and popularity < OPENRUN_POPULARITY_THRESHOLD:
        return False

    if opening_minutes is None:
        return waiting_minutes >= OPENRUN_STRONG_WAIT_MINUTES and popularity >= OPENRUN_POPULARITY_THRESHOLD

    return True


def _extract_brand_key(name: str, known_flagship_names: List[str]) -> str:
    if not name:
        return ""

    for brand in known_flagship_names or []:
        if brand and brand in name:
            return brand

    return name.split()[0] if name.split() else name


def _is_coffee_dominant_for_tour(
    name: str,
    review_stats_cache: Dict[str, Tuple[int, Dict[str, int]]],
    coffee_threshold_ratio: float = 1.4,
) -> bool:
    total, kw_counts = review_stats_cache.get(name, (0, {}))
    if not kw_counts:
        return False

    coffee = kw_counts.get("커피가 맛있어요", 0)
    bread = kw_counts.get("빵이 맛있어요", 0)
    dessert = kw_counts.get("디저트가 맛있어요", 0)

    if coffee <= 0:
        return False

    main_sweet = max(bread, dessert)

    if main_sweet == 0 and coffee > 0:
        return True

    if main_sweet > 0 and (coffee / main_sweet) >= coffee_threshold_ratio:
        return True

    return False


def filter_subway_walk_range(bakeries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    stations = get_subway_stations()
    result = []

    for b in bakeries:
        raw_lat = b.get("lat") if b.get("lat") is not None else b.get("latitude")
        raw_lon = b.get("lon") if b.get("lon") is not None else b.get("longitude")

        if raw_lat in (None, "", 0, "0") or raw_lon in (None, "", 0, "0"):
            continue

        try:
            blat = float(raw_lat)
            blon = float(raw_lon)
        except (TypeError, ValueError):
            continue

        min_walk = 999999.0

        for st in stations:
            d = haversine_distance_km(blat, blon, st["lat"], st["lon"])
            walk_min = estimate_walk_time_minutes(d)
            min_walk = min(min_walk, walk_min)

        if min_walk <= MAX_WALK_FROM_STATION_MIN:
            b["_nearest_subway_walk_min"] = round(min_walk)
            result.append(b)

    return result


def get_menu_focus_score(bakery: Dict[str, Any], query_menus: Dict[str, List[str]]) -> float:
    stats = bakery.get("keyword_details", {}).get("keyword_stats", {}) or {}
    total_count = sum(_to_int(v.get("pos_count"), 0) for v in stats.values()) or 1

    def count_of(kw: str) -> int:
        return _to_int(stats.get(kw, {}).get("pos_count"), 0)

    exact_cnt = sum(count_of(k) for k in query_menus.get("exact", []))
    family_cnt = sum(count_of(k) for k in query_menus.get("family", []))

    exact_ratio = exact_cnt / total_count
    family_ratio = family_cnt / total_count

    score = (
        0.65 * math.log10(exact_cnt + 1)
        + 0.20 * exact_ratio * 10.0
        + 0.10 * math.log10(family_cnt + 1)
        + 0.05 * family_ratio * 10.0
    )
    return score


def rank_bakeries(
    user_query: str,
    candidates: List[Dict[str, Any]],
    menu_keywords: List[str],
    loc_filter: LocationFilter,
    user_lat: Optional[float],
    user_lon: Optional[float],
    transport_mode: TransportMode,
    intent_flags: Dict[str, Any],
    top_k: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    logs: List[str] = []

    before_dedup = len(candidates)
    candidates = _deduplicate_bakeries_by_name_prefer_business_hours(candidates)
    logs.append(f"🏷️ 이름 중복 제거(businessHours 우선): {before_dedup} → {len(candidates)}개")

    review_stats_cache = build_review_stats_cache(candidates)
    logs.append(f"🧮 키워드/리뷰 통계 캐시 생성: {len(review_stats_cache)}개 매장")

    logs.append(f"🚦 이동 수단 모드: {transport_mode.value}")
    pre_filtered = filter_bakeries_by_transport(
        candidates,
        user_lat=user_lat,
        user_lon=user_lon,
        transport_mode=transport_mode,
    )
    logs.append(f"📍 이동수단/거리 기반 1차 필터링: {len(candidates)} → {len(pre_filtered)}개")

    if transport_mode == TransportMode.SUBWAY:
        before = len(pre_filtered)
        pre_filtered = filter_bakeries_by_subway_station_access(
            pre_filtered,
            max_walk_min=MAX_WALK_FROM_STATION_MIN,
        )
        logs.append(
            f"🚇 지하철역 도보 {MAX_WALK_FROM_STATION_MIN}분 이내 매장만 유지: {before} → {len(pre_filtered)}개"
        )

    has_menu_focus = len(menu_keywords) > 0
    is_flagship_tour = intent_flags.get("is_flagship_tour", False)

    precomputed: List[Dict[str, Any]] = []
    max_menu_count = 0

    for b in pre_filtered:
        name = b.get("name") or b.get("slug_en") or ""
        total_reviews, _ = _get_review_stats(b, review_stats_cache)
        popularity = compute_popularity_score(b, review_stats_cache)
        rating = _parse_rating(b)

        menu_count, menu_ratio, menu_match_cnt = _extract_menu_match_stats(
            b,
            menu_keywords,
            review_stats_cache,
        )

        waiting_minutes = _parse_waiting_time_minutes(b)
        opening_minutes = _parse_opening_time_minutes(b)
        has_business_hours = _has_business_hours(b)
        is_flagship = any(flag in name for flag in KNOWN_FLAGSHIP_NAMES)

        precomputed.append(
            {
                "bakery": b,
                "name": name,
                "rating": rating,
                "total_reviews": total_reviews,
                "popularity": popularity,
                "menu_count": menu_count,
                "menu_ratio": menu_ratio,
                "menu_match_cnt": menu_match_cnt,
                "waiting_minutes": waiting_minutes,
                "opening_minutes": opening_minutes,
                "has_business_hours": has_business_hours,
                "is_flagship": is_flagship,
            }
        )

        if menu_count > max_menu_count:
            max_menu_count = menu_count


    logs.append(
        f"📊 메뉴 포커스 여부: {has_menu_focus}, 최대 메뉴 언급 수: {max_menu_count}, 전처리 후보 수: {len(precomputed)}"
    )

    if has_menu_focus:
        before_menu_filter = len(precomputed)
        menu_matched = [
            row for row in precomputed
            if row["menu_count"] > 0
            or row["menu_ratio"] > 0
            or row["menu_match_cnt"] > 0
        ]

        if menu_matched:
            precomputed = menu_matched
            logs.append(
                f"🍞 메뉴 2차 하드 필터 적용: {before_menu_filter} → {len(precomputed)}개"
            )
        else:
            logs.append(
                "⚠️ 메뉴 키워드와 직접 매칭되는 후보가 없어 메뉴 2차 하드 필터는 생략합니다."
            )
    with_business_hours = [row for row in precomputed if row["has_business_hours"]]
    if with_business_hours:
        logs.append(f"🕒 businessHours 보유 매장만 추천 대상으로 유지: {len(precomputed)} → {len(with_business_hours)}개")
        filtered_for_scoring = with_business_hours
    else:
        filtered_for_scoring = precomputed
        logs.append("⚠️ businessHours 있는 매장이 없어 전체 후보를 유지합니다.")

    scored_rows: List[Tuple[float, Dict[str, Any]]] = []

    for row in filtered_for_scoring:
        bakery = row["bakery"]
        rating = row["rating"]
        total_reviews = row["total_reviews"]
        popularity = row["popularity"]
        menu_count = row["menu_count"]
        menu_ratio = row["menu_ratio"]
        menu_match_cnt = row["menu_match_cnt"]
        waiting_minutes = row["waiting_minutes"]
        opening_minutes = row["opening_minutes"]
        is_flagship = row["is_flagship"]
        name = row["name"]

        base_score = 0.0

        if has_menu_focus:
            normalized_menu_strength = 0.0
            if max_menu_count > 0:
                normalized_menu_strength = menu_count / max_menu_count

            base_score = (
                5.5 * normalized_menu_strength
                + 2.5 * menu_ratio
                + 1.3 * menu_match_cnt
                + 1.4 * (rating / 5.0)
                + 0.8 * (math.log10(total_reviews + 1) / math.log10(50000 + 1))
            )
        else:
            base_score = (
                0.60 * (rating / 5.0)
                + 0.40 * (math.log10(total_reviews + 1) / math.log10(50000 + 1))
            ) * 10.0

        if is_flagship_tour and is_flagship:
            base_score += 1.5

        if is_flagship_tour and _is_coffee_dominant_for_tour(name, review_stats_cache):
            base_score -= 2.0

        if _is_openrun_candidate(popularity, total_reviews, waiting_minutes, opening_minutes):
            openrun_score = _compute_openrun_score(
                popularity=popularity,
                total_reviews=total_reviews,
                waiting_minutes=waiting_minutes,
                opening_minutes=opening_minutes,
                menu_count=menu_count,
                menu_ratio=menu_ratio,
            )
            base_score += min(openrun_score * 0.35, 2.5)

            arrival_minutes = _recommended_arrival_time(opening_minutes, waiting_minutes)
            if arrival_minutes is not None:
                bakery["_recommended_arrival_time"] = _minutes_to_hhmm(arrival_minutes)

        bakery["_ranking_score"] = round(base_score, 4)
        bakery["_popularity_score"] = round(popularity, 4)
        bakery["_menu_count"] = menu_count
        bakery["_menu_ratio"] = round(menu_ratio, 4)
        bakery["_menu_match_cnt"] = menu_match_cnt
        bakery["_total_reviews"] = total_reviews

        scored_rows.append((base_score, bakery))

    scored_rows.sort(
        key=lambda x: (
            x[0],
            x[1].get("_menu_match_cnt", 0),
            x[1].get("_menu_count", 0),
            x[1].get("_popularity_score", 0.0),
            _parse_rating(x[1]),
        ),
        reverse=True,
    )

    ranked_bakeries = [b for _, b in scored_rows]

    if top_k is not None and top_k > 0:
        ranked_bakeries = ranked_bakeries[:top_k]

    logs.append(f"🏅 최종 랭킹 완료: {len(ranked_bakeries)}개 반환")
    return ranked_bakeries, logs