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
    _parse_waiting_time_minutes,
    _parse_opening_time_minutes,
    _recommended_arrival_time,
)

from location_module import (
    find_nearest_subway_station,
    get_subway_stations,
)

# -----------------------------
# 상수 정의
# -----------------------------
MAX_WALK_MINUTES = 20
MAX_WALK_FROM_STATION_MIN = 20
MAX_TRANSIT_DISTANCE_KM = 20

# 오픈런 관련 상수
OPENRUN_MIN_WAIT_MINUTES = 15
OPENRUN_STRONG_WAIT_MINUTES = 30
OPENRUN_EARLY_OPEN_THRESHOLD = 10 * 60  # 10:00 이전 오픈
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


# -----------------------------
# 공통 유틸
# -----------------------------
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


# -----------------------------
# business hours 관련
# -----------------------------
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


# -----------------------------
# 리뷰 통계/인기도 계산
# -----------------------------
def build_review_stats_cache(bakeries: List[Dict[str, Any]]) -> Dict[str, Tuple[int, Dict[str, int]]]:
    cache: Dict[str, Tuple[int, Dict[str, int]]] = {}

    for b in bakeries:
        name = b.get("name") or b.get("slug_en")
        if not name:
            continue

        total = 0
        kw_counts: Dict[str, int] = {}

        for rk in b.get("review_keywords") or []:
            kw = rk.get("keyword")
            cnt = _to_int(rk.get("count"), 0)
            if not kw:
                continue
            total += cnt
            kw_counts[kw] = kw_counts.get(kw, 0) + cnt

        cache[name] = (total, kw_counts)

    return cache


def _parse_rating(bakery: Dict[str, Any]) -> float:
    return _safe_rating(bakery)


def compute_popularity_score(
    bakery: Dict[str, Any],
    review_stats_cache: Dict[str, Tuple[int, Dict[str, int]]],
) -> float:
    name = bakery.get("name") or bakery.get("slug_en") or ""
    rating = _parse_rating(bakery)
    total_reviews, _ = review_stats_cache.get(name, (0, {}))

    rating_norm = (rating / 5.0) if rating > 0 else 0.5
    max_reviews = 50000.0
    review_norm = log10(total_reviews + 1) / log10(max_reviews + 1)

    popularity = 0.60 * rating_norm + 0.40 * review_norm
    return popularity * 10.0


# -----------------------------
# 메뉴 키워드 / 빵지순례 의도
# -----------------------------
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


# -----------------------------
# 거리/이동수단 필터링
# -----------------------------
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


# -----------------------------
# 오픈런 판단 / 점수
# -----------------------------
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


# -----------------------------
# 기타 보조 로직
# -----------------------------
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


# -----------------------------
# 최종 랭킹
# -----------------------------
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

    # 0. 이름 중복 제거 (businessHours 있는 매장 우선)
    before_dedup = len(candidates)
    candidates = _deduplicate_bakeries_by_name_prefer_business_hours(candidates)
    logs.append(f"🏷️ 이름 중복 제거(businessHours 우선): {before_dedup} → {len(candidates)}개")

    # 1. 리뷰 통계 캐시
    review_stats_cache = build_review_stats_cache(candidates)
    logs.append(f"🧮 리뷰 통계 캐시 생성: {len(review_stats_cache)}개 매장")

    # 2. 이동수단 기반 필터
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

    # 3. 전처리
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

    # 4. businessHours 없는 매장 제외 우선 적용
    with_business_hours = [row for row in precomputed if row["has_business_hours"]]
    if with_business_hours:
        logs.append(f"🕒 businessHours 보유 매장만 추천 대상으로 유지: {len(precomputed)} → {len(with_business_hours)}개")
        filtered_for_scoring = with_business_hours
    else:
        filtered_for_scoring = precomputed
        logs.append("⚠️ businessHours 있는 매장이 없어 전체 후보를 유지합니다.")

    # 5. 메뉴 포커스 컷
    if has_menu_focus:
        if max_menu_count <= 0:
            logs.append("⚠️ 메뉴 언급이 거의 없어 메뉴 기반 컷을 적용하지 않습니다.")
        else:
            min_abs = 3
            min_rel = int(max_menu_count * 0.1)
            threshold = max(min_abs, min_rel)

            menu_filtered = [row for row in filtered_for_scoring if row["menu_count"] >= threshold]
            logs.append(f"✂ 메뉴 언급 컷 임계값: {threshold}회 이상인 매장만 우선 유지")

            if menu_filtered:
                filtered_for_scoring = menu_filtered
            else:
                logs.append("⚠️ 메뉴 컷 적용 시 전부 제거되어 기존 후보를 유지합니다.")

    # 6. 빵지순례 모드일 때 커피 중심 매장 약한 필터
    if is_flagship_tour:
        before = len(filtered_for_scoring)
        filtered_tour = []
        for row in filtered_for_scoring:
            if _is_coffee_dominant_for_tour(row["name"], review_stats_cache):
                continue
            filtered_tour.append(row)

        if filtered_tour:
            filtered_for_scoring = filtered_tour
            logs.append(f"☕ 커피 중심 매장 제외(빵지순례 모드): {before} → {len(filtered_for_scoring)}개")

    # 7. 실제 점수 계산
    scored_rows: List[Dict[str, Any]] = []

    for row in filtered_for_scoring:
        b = dict(row["bakery"])
        name = row["name"]
        rating = row["rating"]
        total_reviews = row["total_reviews"]
        popularity = row["popularity"]
        menu_count = row["menu_count"]
        menu_ratio = row["menu_ratio"]
        menu_match_cnt = row["menu_match_cnt"]
        waiting_minutes = row["waiting_minutes"]
        opening_minutes = row["opening_minutes"]
        has_business_hours = row["has_business_hours"]
        is_flagship = row["is_flagship"]

        rating_norm = _clamp(rating / 5.0, 0.0, 1.0)
        pop_norm = _clamp(popularity / 10.0, 0.0, 1.0)
        review_norm = log10(total_reviews + 1) / log10(50000 + 1)
        menu_raw = log10(menu_count + 1) if menu_count > 0 else 0.0

        # 핵심 수정:
        # 메뉴 검색일 때는 평점 + 메뉴언급량 + 메뉴비율 + 인기도를 함께 보되
        # 평점 비중을 충분히 유지
        if has_menu_focus:
            rank_score = (
                0.30 * (rating_norm * 10.0)
                + 0.35 * (menu_raw * 3.0)
                + 0.20 * (menu_ratio * 10.0)
                + 0.15 * (pop_norm * 10.0)
            )

            if menu_match_cnt > 0:
                rank_score += min(0.25 * menu_match_cnt, 0.6)
        else:
            rank_score = (
                0.45 * (rating_norm * 10.0)
                + 0.35 * (pop_norm * 10.0)
                + 0.20 * (review_norm * 10.0)
            )

        if is_flagship_tour and is_flagship:
            rank_score += 1.0

        if has_business_hours:
            rank_score += 0.3

        openrun_score = _compute_openrun_score(
            popularity=popularity,
            total_reviews=total_reviews,
            waiting_minutes=waiting_minutes,
            opening_minutes=opening_minutes,
            menu_count=menu_count,
            menu_ratio=menu_ratio,
        )

        is_openrun = _is_openrun_candidate(
            popularity=popularity,
            total_reviews=total_reviews,
            waiting_minutes=waiting_minutes,
            opening_minutes=opening_minutes,
        )

        recommended_arrival = _recommended_arrival_time(
            opening_minutes=opening_minutes,
            waiting_minutes=waiting_minutes,
        )

        b["_rank_score"] = round(rank_score, 4)
        b["_openrun_score"] = round(openrun_score, 4)
        b["_is_openrun_candidate"] = is_openrun
        b["_recommended_arrival_time"] = recommended_arrival
        b["_waiting_time_minutes"] = waiting_minutes
        b["_opening_time"] = _minutes_to_hhmm(opening_minutes)
        b["_total_reviews"] = total_reviews
        b["_menu_count"] = menu_count
        b["_menu_ratio"] = round(menu_ratio, 6)
        b["_popularity_score"] = round(popularity, 4)
        b["_rating_score"] = round(rating, 4)
        b["_has_business_hours"] = has_business_hours

        scored_rows.append(
            {
                "bakery": b,
                "name": name,
                "rank_score": rank_score,
                "openrun_score": openrun_score,
                "is_openrun": is_openrun,
                "opening_minutes": opening_minutes if opening_minutes is not None else 9999,
                "total_reviews": total_reviews,
            }
        )

    # 8. 기본 점수순 정렬
    scored_rows.sort(
        key=lambda x: (
            x["rank_score"],
            x["openrun_score"],
            x["total_reviews"],
        ),
        reverse=True,
    )

    # 9. 오픈런 우선 배치
    openrun_rows = [r for r in scored_rows if r["is_openrun"]]
    normal_rows = [r for r in scored_rows if not r["is_openrun"]]

    openrun_rows.sort(
        key=lambda x: (
            0 if x["opening_minutes"] == 9999 else 1,
            x["opening_minutes"] if x["opening_minutes"] != 9999 else 9999,
            -x["openrun_score"],
            -x["rank_score"],
        )
    )

    normal_rows.sort(
        key=lambda x: (
            x["rank_score"],
            x["openrun_score"],
            x["total_reviews"],
        ),
        reverse=True,
    )

    final_rows = openrun_rows + normal_rows

    # 10. 빵지순례 모드 브랜드 중복 완화
    if is_flagship_tour and final_rows:
        deduped_rows: List[Dict[str, Any]] = []
        used_brands = set()

        for row in final_rows:
            brand_key = _extract_brand_key(row["name"], KNOWN_FLAGSHIP_NAMES)
            if brand_key and brand_key in used_brands:
                continue
            deduped_rows.append(row)
            if brand_key:
                used_brands.add(brand_key)

        if len(deduped_rows) >= max(3, min(len(final_rows), top_k or len(final_rows))):
            final_rows = deduped_rows
            logs.append("🏷️ 빵지순례 모드 브랜드 중복 최소화 적용")

    # 11. 최종 top_k
    if top_k is not None and top_k > 0:
        final_rows = final_rows[:top_k]

    ranked_bakeries = [row["bakery"] for row in final_rows]

    openrun_count = sum(1 for row in final_rows if row["is_openrun"])
    logs.append(f"🔥 오픈런 후보 수: {openrun_count}")
    logs.append(f"✅ 최종 랭킹/배치 완료: {len(ranked_bakeries)}개 매장")

    return ranked_bakeries, logs