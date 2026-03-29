from __future__ import annotations

import math
import os
import re
import json
import logging
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from urllib.parse import quote

from schemas import LocationFilter, TransportMode

from region_config import (
    REGION_CITY_MAP,
    CITY_DISTRICT_MAP,
    CITY_ALIAS_MAP,
    DISTRICT_ALIAS_MAP,
    DISTRICT_ALIAS_MULTI_MAP,
    DISTRICT_TO_CITY_MAP,
    normalize_city,
    normalize_district,
    infer_city_from_district,
    normalize_admin_pair,
    get_all_city_tokens,
    get_all_district_tokens,
)

logger = logging.getLogger("evenoven.ai.location_module")

KAKAO_REST_API_KEY = os.getenv("KAKAO_REST_API_KEY", "").strip()

BASE_DIR = Path(__file__).resolve().parent
SUBWAY_JSON_PATH = BASE_DIR / "subway_transfer_grouped.json"
if not SUBWAY_JSON_PATH.exists():
    SUBWAY_JSON_PATH = BASE_DIR / "data" / "subway_transfer_grouped.json"

SUBWAY_STATIONS: List[Dict[str, Any]] = []


# --------------------------------------------------
# 이동 수단 파싱
# --------------------------------------------------

def detect_transport_mode(user_query: str) -> Tuple[TransportMode, List[str]]:
    logs: List[str] = []
    q = (user_query or "").replace(" ", "")

    if any(kw in q for kw in ["도보로", "도보를이용", "걸어서", "걸어가", "걷기", "도보"]):
        logs.append("🚶 이동 수단 인식: 도보 기준 동선 최적화")
        return TransportMode.WALK, logs

    if any(kw in q for kw in ["지하철로", "지하철을이용", "전철로", "전철을이용", "지하철", "전철"]):
        logs.append("🚇 이동 수단 인식: 지하철 기준 동선 최적화")
        return TransportMode.SUBWAY, logs

    if "버스" in q:
        logs.append("🚌 이동 수단 인식: 버스 기준 동선 최적화")
        return TransportMode.BUS, logs

    if "대중교통" in q:
        logs.append("🚉🚌 이동 수단 인식: 지하철+버스 혼합(대중교통) 기준 동선 최적화")
        return TransportMode.TRANSIT_MIXED, logs

    if any(kw in q for kw in ["차로", "운전해서", "자차로", "드라이브해서", "자차", "자동차", "운전"]):
        logs.append("🚗 이동 수단 인식: 자차 기준 동선 최적화")
        return TransportMode.CAR, logs

    logs.append("ℹ️ 이동 수단 명시 없음 → 기본값 대중교통(지하철+버스 혼합)")
    return TransportMode.TRANSIT_MIXED, logs


# --------------------------------------------------
# 위경도 거리 계산
# --------------------------------------------------

def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return radius * c


def estimate_walk_time_minutes(distance_km: float) -> int:
    if distance_km <= 0:
        return 0
    return max(1, int(round((distance_km / 4.2) * 60)))


def estimate_drive_time_minutes(distance_km: float) -> int:
    if distance_km <= 0:
        return 0
    return max(1, int(round((distance_km / 28.0) * 60)))


def estimate_transit_time_minutes(distance_km: float) -> int:
    if distance_km <= 0:
        return 0
    return max(5, int(round((distance_km / 20.0) * 60 + 8)))


def _infer_point_radius_km_from_text(text: str) -> float:
    q = _normalize_whitespace(text).replace(" ", "")
    if any(token in q for token in ["도보", "걸어서", "걸어", "walk"]):
        return 1.5
    if any(token in q for token in ["지하철", "전철", "subway"]):
        return 5.0
    if any(token in q for token in ["버스", "대중교통", "환승", "transit"]):
        return 6.0
    if any(token in q for token in ["자차", "자동차", "운전", "차로", "car"]):
        return 12.0
    return 2.0


# --------------------------------------------------
# 문자열/행정구역 유틸
# --------------------------------------------------

def _safe_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None"):
            return default
        return float(value)
    except Exception:
        return default


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", _safe_str(text)).strip()


def _find_longest_city_token(text: str) -> str:
    haystack = _normalize_whitespace(text)
    matched = ""
    for token in get_all_city_tokens():
        if token and token in haystack and len(token) > len(matched):
            normalized = normalize_city(token)
            if normalized:
                matched = normalized
    return matched


def _find_longest_district_token(text: str, city: str = "") -> str:
    haystack = _normalize_whitespace(text)
    normalized_city = normalize_city(city) if city else None

    matched = ""
    for token in get_all_district_tokens():
        if token and token in haystack:
            normalized = normalize_district(token, city=normalized_city)
            if normalized and len(normalized) > len(matched):
                matched = normalized
    return matched


def _extract_city_district_from_address(addr: str) -> Tuple[str, str]:
    text = _normalize_whitespace(addr)
    if not text:
        return "", ""

    city = _find_longest_city_token(text)
    district = _find_longest_district_token(text, city=city)

    if district and not city:
        city = infer_city_from_district(district) or ""

    normalized = normalize_admin_pair(city=city, district=district)
    return normalized.get("city") or "", normalized.get("district") or ""


def _address_candidates(bakery: Dict[str, Any]) -> List[str]:
    candidates = [
        _safe_str(bakery.get("address")),
        _safe_str(bakery.get("road_address")),
        _safe_str(bakery.get("jibun_address")),
        _safe_str(bakery.get("roadAddress")),
        _safe_str(bakery.get("jibunAddress")),
    ]
    return [x for x in candidates if x]


def _trim_place_candidate_edges(text: str) -> str:
    value = _safe_str(text)
    value = re.sub(r"^[,\.\-\s]+", "", value)
    value = re.sub(r"[,.\-\s]+$", "", value)
    return value.strip()


def _extract_address_like_candidate(text: str) -> str:
    q = _normalize_whitespace(text)
    patterns = [
        r"([가-힣0-9]+\s+(?:시|군|구)\s+[가-힣0-9]+\s+(?:구|군|읍|면|동|리))",
        r"([가-힣0-9]+\s+(?:구|군|읍|면|동|리)\s+[가-힣0-9]+(?:로|길))",
    ]
    for pat in patterns:
        m = re.search(pat, q)
        if m:
            return _trim_place_candidate_edges(m.group(1))
    return ""


def _cleanup_query_for_place_candidate(text: str) -> str:
    q = _normalize_whitespace(text)

    removals = [
        "추천해줘", "추천", "빵집", "베이커리", "맛집", "디저트",
        "찾아줘", "알려줘", "근처", "주변", "인근", "부근",
        "루트", "동선", "코스", "일정",
    ]
    for token in removals:
        q = q.replace(token, " ")

    return _normalize_whitespace(q)


def _is_pure_admin_token(cand: str) -> bool:
    city = _find_longest_city_token(cand)
    district = _find_longest_district_token(cand, city=city)
    return cand in {x for x in [city, district] if x}


def extract_general_place_candidates(text: str) -> List[str]:
    candidates: List[str] = []

    address_like = _extract_address_like_candidate(text)
    if address_like:
        candidates.append(address_like)

    near_patterns = [
        r"([가-힣0-9A-Za-z][가-힣0-9A-Za-z\s\-\&]{1,40}?)\s*(?:근처|주변|인근|부근|쪽)",
        r"([가-힣0-9A-Za-z][가-힣0-9A-Za-z\s\-\&]{1,40}?)\s*에서",
    ]
    for pat in near_patterns:
        for m in re.finditer(pat, text):
            raw = _trim_place_candidate_edges(m.group(1))
            if raw:
                candidates.append(raw)

    cleaned = _cleanup_query_for_place_candidate(text)
    cleaned = _trim_place_candidate_edges(cleaned)
    if cleaned:
        candidates.append(cleaned)

    uniq: List[str] = []
    seen = set()
    menuish_only = re.compile(
        r"^(" + "|".join([
            # 크로와상 표기 변형 모두 포함
            "크로와상", "크루아상", "크로아상", "croissant",
            "소금빵", "에그타르트", "휘낭시에", "마들렌",
            "식빵", "베이글", "도넛", "케이크", "쿠키", "타르트",
            "바게트", "머핀", "브리오슈", "프레첼",
            "까눌레", "스콘", "마카롱", "파이", "롤케이크",
            "맛집", "빵집", "베이커리",
        ]) + r")$"
    )

    for cand in candidates:
        cand = _trim_place_candidate_edges(cand)
        if not cand:
            continue
        if len(cand) < 2:
            continue
        if _is_pure_admin_token(cand):
            continue
        if menuish_only.match(cand):
            continue
        if cand not in seen:
            seen.add(cand)
            uniq.append(cand)

    return uniq


def _normalize_place_anchor(text: str) -> str:
    value = _normalize_whitespace(text)
    value = re.sub(r"\s+", "", value)

    for token in [
        "근처", "주변", "인근", "부근", "쪽",
        "추천해줘", "추천", "맛집", "빵집", "베이커리", "디저트",
        "찾아줘", "알려줘", "루트", "동선", "코스", "일정",
    ]:
        value = value.replace(token, "")

    return value.strip()


def _is_anchor_match(anchor: str, place: Dict[str, Any]) -> bool:
    a = _normalize_place_anchor(anchor)
    if not a:
        return False

    place_name = _normalize_place_anchor(place.get("place_name"))
    query_name = _normalize_place_anchor(place.get("query"))
    address_name = _normalize_place_anchor(place.get("address_name"))
    road_name = _normalize_place_anchor(place.get("road_address_name"))

    haystacks = [place_name, query_name, address_name, road_name]

    for h in haystacks:
        if a and h and (a in h or h in a):
            return True

    suffixes = ["대학교", "대", "역", "공항", "터미널", "병원", "시장", "해수욕장"]
    for suffix in suffixes:
        if a.endswith(suffix):
            core = a
            for h in haystacks:
                if core and h and core in h:
                    return True
            return False

    tokens = re.findall(r"[가-힣A-Za-z0-9]{2,}", a)
    if not tokens:
        return False

    for token in sorted(tokens, key=len, reverse=True):
        for h in haystacks:
            if token in h:
                return True

    return False


# --------------------------------------------------
# 전국 지하철역 정보
# --------------------------------------------------

def load_subway_stations_from_json() -> List[Dict[str, Any]]:
    stations: List[Dict[str, Any]] = []

    if not SUBWAY_JSON_PATH.exists():
        logger.warning("⚠️ 지하철 JSON 파일 없음: %s", SUBWAY_JSON_PATH)
        return stations

    try:
        with SUBWAY_JSON_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        logger.warning("⚠️ 지하철 JSON 파싱 실패: %s", e)
        return stations

    if not isinstance(data, dict):
        logger.warning("⚠️ 지하철 JSON 구조가 dict가 아닙니다.")
        return stations

    for line_name, line_stations in data.items():
        if not isinstance(line_stations, list):
            continue

        for item in line_stations:
            if not isinstance(item, dict):
                continue
            if not item.get("is_operational", True):
                continue

            station_name = _safe_str(item.get("station_name") or item.get("name"))
            if not station_name:
                continue

            lat = _safe_float(item.get("lat"), 0.0)
            lng = _safe_float(item.get("lng", item.get("lon")), 0.0)
            if lat == 0.0 or lng == 0.0:
                continue

            stations.append({
                "station_name": station_name,
                "name": station_name,
                "line": _safe_str(item.get("line") or line_name),
                "address": _safe_str(item.get("address")),
                "lat": lat,
                "lng": lng,
                "lon": lng,
                "is_operational": True,
                "available_transfers": list(item.get("available_transfers") or []),
            })

    logger.info("전국 지하철역 로드 완료: %d개", len(stations))
    return stations


def load_daejeon_subway_stations_from_json() -> List[Dict[str, Any]]:
    return load_subway_stations_from_json()


def get_subway_stations(force_reload: bool = False) -> List[Dict[str, Any]]:
    global SUBWAY_STATIONS

    if force_reload or not SUBWAY_STATIONS:
        SUBWAY_STATIONS = load_subway_stations_from_json()

    return SUBWAY_STATIONS


def find_nearest_subway_station(lat: float, lon: float) -> Tuple[str, float, float]:
    try:
        user_lat = float(lat)
        user_lon = float(lon)
    except Exception:
        return "", 0.0, 0.0

    stations = get_subway_stations()
    if not stations:
        return "", 0.0, 0.0

    best_station_name = ""
    best_lat = 0.0
    best_lon = 0.0
    best_distance = float("inf")

    for station in stations:
        st_lat = _safe_float(station.get("lat"), 0.0)
        st_lon = _safe_float(station.get("lon", station.get("lng")), 0.0)

        if st_lat == 0.0 or st_lon == 0.0:
            continue

        dist_km = haversine_distance_km(user_lat, user_lon, st_lat, st_lon)
        if dist_km < best_distance:
            best_distance = dist_km
            best_station_name = _safe_str(station.get("station_name") or station.get("name"))
            best_lat = st_lat
            best_lon = st_lon

    if not best_station_name:
        return "", 0.0, 0.0

    return best_station_name, best_lat, best_lon


# --------------------------------------------------
# Kakao 로컬 API
# --------------------------------------------------

def build_kakao_place_url(name: str, lat: float, lon: float) -> str:
    place_name = quote(_safe_str(name)) if _safe_str(name) else ""
    try:
        lat_val = float(lat)
        lon_val = float(lon)
    except Exception:
        lat_val = 0.0
        lon_val = 0.0

    if lat_val == 0.0 or lon_val == 0.0:
        if place_name:
            return f"https://map.kakao.com/link/search/{place_name}"
        return ""

    if place_name:
        return f"https://map.kakao.com/link/map/{place_name},{lat_val},{lon_val}"
    return f"https://map.kakao.com/link/map/{lat_val},{lon_val}"


def _empty_kakao_place(query: str = "") -> Dict[str, Any]:
    return {
        "query": _safe_str(query),
        "place_name": "",
        "address_name": "",
        "road_address_name": "",
        "lat": 0.0,
        "lon": 0.0,
        "city": "",
        "district": "",
    }


def _postprocess_kakao_place(query: str, place: Dict[str, Any]) -> Dict[str, Any]:
    result = _empty_kakao_place(query)

    place_name = _safe_str(place.get("place_name"))
    address_name = _safe_str(place.get("address_name"))
    road_address_name = _safe_str(place.get("road_address_name"))

    lat = 0.0
    lon = 0.0
    try:
        lat = float(place.get("y", 0.0) or 0.0)
        lon = float(place.get("x", 0.0) or 0.0)
    except Exception:
        lat = 0.0
        lon = 0.0

    addr_for_parse = road_address_name or address_name
    city, district = _extract_city_district_from_address(addr_for_parse)

    result.update({
        "query": _safe_str(query),
        "place_name": place_name,
        "address_name": address_name,
        "road_address_name": road_address_name,
        "lat": lat,
        "lon": lon,
        "city": city,
        "district": district,
    })
    return result


def _kakao_keyword_search_detail(query: str) -> Dict[str, Any]:
    api_key = KAKAO_REST_API_KEY
    if not api_key:
        logger.warning(
            "[KakaoLocal] KAKAO_REST_API_KEY 미설정으로 위치 검색을 건너뜁니다. query=%s",
            query,
        )
        return _empty_kakao_place(query)

    headers = {"Authorization": f"KakaoAK {api_key}"}
    url = "https://dapi.kakao.com/v2/local/search/keyword.json"

    try:
        resp = requests.get(
            url,
            headers=headers,
            params={"query": query},
            timeout=5,
        )
        resp.raise_for_status()

        data = resp.json()
        docs = data.get("documents", [])
        if not docs:
            logger.info("[KakaoLocal] 검색 결과 없음. query=%s", query)
            return _empty_kakao_place(query)

        return _postprocess_kakao_place(query, docs[0])

    except Exception as e:
        logger.warning("[KakaoLocal] 검색 실패. query=%s error=%s", query, e)
        return _empty_kakao_place(query)


def _format_kakao_place_log(place: Dict[str, Any]) -> str:
    return (
        f"place_name={place.get('place_name')}, "
        f"city={place.get('city')}, district={place.get('district')}, "
        f"lat={place.get('lat')}, lon={place.get('lon')}"
    )


def _build_point_filter_from_kakao_place(
    place: Dict[str, Any],
    fallback_city: str = "",
    fallback_district: str = "",
    radius_km: float = 1.3,
) -> Optional[LocationFilter]:
    lat = _safe_float(place.get("lat"), 0.0)
    lon = _safe_float(place.get("lon"), 0.0)

    if lat == 0.0 or lon == 0.0:
        return None

    city = normalize_city(place.get("city")) or normalize_city(fallback_city)
    district = normalize_district(place.get("district"), city=city) or normalize_district(
        fallback_district,
        city=city,
    )
    if district and not city:
        city = infer_city_from_district(district)

    return LocationFilter(
        kind="point",
        name=_safe_str(place.get("place_name")) or _safe_str(place.get("query")),
        lat=lat,
        lon=lon,
        radius_km=radius_km,
        city=city,
        district=district,
    )


def _build_verified_point_filter(
    place: Dict[str, Any],
    anchor_text: str,
    fallback_city: str = "",
    fallback_district: str = "",
    radius_km: float = 1.3,
) -> Optional[LocationFilter]:
    if not _is_anchor_match(anchor_text, place):
        logger.info(
            "[LocationVerify] reject kakao place | anchor=%s | place_name=%s | query=%s",
            anchor_text,
            place.get("place_name"),
            place.get("query"),
        )
        return None

    return _build_point_filter_from_kakao_place(
        place,
        fallback_city=fallback_city,
        fallback_district=fallback_district,
        radius_km=radius_km,
    )


# --------------------------------------------------
# 위치 파싱
# --------------------------------------------------

def _extract_admin_area_near_expression(text: str) -> Tuple[str, str, str]:
    q = _normalize_whitespace(text)
    m = re.search(r"([가-힣0-9A-Za-z\s]+?)\s*(근처|주변|인근|부근|쪽)", q)
    if not m:
        return "", "", ""

    area_name = _trim_place_candidate_edges(m.group(1))
    if not area_name:
        return "", "", ""

    normalized = normalize_admin_pair(
        city=_find_longest_city_token(area_name),
        district=_find_longest_district_token(area_name),
    )
    return area_name, normalized.get("city") or "", normalized.get("district") or ""


def extract_location_from_query(text: str) -> Tuple[LocationFilter, List[str]]:
    logs: List[str] = []
    text = _normalize_whitespace(text)

    detected_city = _find_longest_city_token(text)
    detected_district = _find_longest_district_token(text, city=detected_city)

    if detected_district and not detected_city:
        detected_city = infer_city_from_district(detected_district) or ""

    address_like = _extract_address_like_candidate(text)
    if address_like:
        place = _kakao_keyword_search_detail(address_like)
        point_filter = _build_point_filter_from_kakao_place(
            place,
            fallback_city=detected_city,
            fallback_district=detected_district,
            radius_km=_infer_point_radius_km_from_text(text),
        )
        if point_filter:
            logs.append(f"   📍 Kakao 주소 위치 인식: {_format_kakao_place_log(place)}")
            return point_filter, logs
        logs.append(f"   ⚠️ Kakao 위치 검색 실패: '{address_like}'")

    area_name, area_city, area_district = _extract_admin_area_near_expression(text)
    if area_name:
        search_city = detected_city
        search_district = detected_district

        if area_city:
            search_city = area_city
            search_district = ""
        elif area_district:
            if not search_city:
                search_city = infer_city_from_district(area_district) or ""
            search_district = area_district

        kakao_query = " ".join(
            x for x in [search_city, area_district or area_city or area_name] if x
        ).strip()

        place = _kakao_keyword_search_detail(kakao_query)
        point_filter = _build_verified_point_filter(
            place,
            anchor_text=area_name,
            fallback_city=search_city,
            fallback_district=search_district,
            radius_km=_infer_point_radius_km_from_text(text),
        )
        if point_filter:
            logs.append(
                f"   📍 Kakao 근처 위치 인식(검증통과): anchor='{area_name}', {_format_kakao_place_log(place)}"
            )
            return point_filter, logs

        logs.append(
            f"   ⚠️ Kakao 근처 위치 검증 실패: anchor='{area_name}', query='{kakao_query}', result={_format_kakao_place_log(place)}"
        )

        if search_city and search_district:
            logs.append(f"   📍 근처 anchor 불일치 → 행정구역 범위 사용: city={search_city}, district={search_district}")
            return (
                LocationFilter(
                    kind="district",
                    city=search_city,
                    district=search_district,
                ),
                logs,
            )

        if search_city:
            logs.append(f"   📍 근처 anchor 불일치 → 도시 범위 사용: city={search_city}")
            return (
                LocationFilter(
                    kind="city",
                    city=search_city,
                ),
                logs,
            )

    m_station = re.search(r"([가-힣0-9A-Za-z]+역)", text)
    if m_station:
        name = _safe_str(m_station.group(1))
        kakao_query = f"{detected_city} {name}".strip() if detected_city else name
        place = _kakao_keyword_search_detail(kakao_query)

        point_filter = _build_verified_point_filter(
            place,
            anchor_text=name,
            fallback_city=detected_city,
            fallback_district=detected_district,
            radius_km=_infer_point_radius_km_from_text(text),
        )
        if point_filter:
            logs.append(f"   📍 Kakao 역 위치 인식: {_format_kakao_place_log(place)}")
            return point_filter, logs

        logs.append(
            f"   ⚠️ Kakao 역 위치 검증 실패: anchor='{name}', query='{kakao_query}', result={_format_kakao_place_log(place)}"
        )

    place_candidates = extract_general_place_candidates(text)
    if place_candidates:
        logs.append(f"   🧩 일반 장소명 후보 추출: {place_candidates}")

    for cand in place_candidates:
        search_queries: List[str] = []

        if detected_city and detected_district:
            search_queries.append(f"{detected_city} {detected_district} {cand}".strip())
        if detected_city:
            search_queries.append(f"{detected_city} {cand}".strip())
        if detected_district:
            search_queries.append(f"{detected_district} {cand}".strip())
        search_queries.append(cand)

        uniq_queries: List[str] = []
        seen = set()
        for q in search_queries:
            q = _normalize_whitespace(q)
            if q and q not in seen:
                seen.add(q)
                uniq_queries.append(q)

        for kakao_query in uniq_queries:
            place = _kakao_keyword_search_detail(kakao_query)
            point_filter = _build_verified_point_filter(
                place,
                anchor_text=cand,
                fallback_city=detected_city,
                fallback_district=detected_district,
                radius_km=_infer_point_radius_km_from_text(text),
            )
            if point_filter:
                logs.append(
                    f"   📍 Kakao 일반 장소 위치 인식(검증통과): anchor='{cand}', query='{kakao_query}', {_format_kakao_place_log(place)}"
                )
                return point_filter, logs

            logs.append(
                f"   ⚠️ Kakao 일반 장소 검증 실패: anchor='{cand}', query='{kakao_query}', result={_format_kakao_place_log(place)}"
            )

    if detected_city and detected_district:
        logs.append(f"   📍 행정구역 기반 검색(범위): city={detected_city}, district={detected_district}")
        return (
            LocationFilter(
                kind="district",
                city=detected_city,
                district=detected_district,
            ),
            logs,
        )

    if detected_city:
        logs.append(f"   📍 행정구역 기반 검색(범위): city={detected_city}")
        return (
            LocationFilter(
                kind="city",
                city=detected_city,
            ),
            logs,
        )

    if detected_district:
        inferred_city = infer_city_from_district(detected_district)
        logs.append(
            f"   📍 행정구역 기반 검색(범위): city={inferred_city or '미지정'}, district={detected_district}"
        )
        return (
            LocationFilter(
                kind="district",
                city=inferred_city,
                district=detected_district,
            ),
            logs,
        )

    logs.append("   ℹ️ 위치/행정구역 언급 없음 → 위치 없음(keyword fallback 사용)")
    return (
        LocationFilter(kind="none"),
        logs,
    )


# --------------------------------------------------
# 빵집 어노테이션
# --------------------------------------------------

def annotate_admin_areas_to_bakeries(bakeries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []

    for bakery in bakeries:
        item = dict(bakery)

        normalized = normalize_admin_pair(
            region=item.get("region"),
            city=item.get("city"),
            district=item.get("district"),
        )

        if not normalized.get("city") or not normalized.get("district"):
            joined_addr = " ".join(_address_candidates(item))
            guessed_city, guessed_district = _extract_city_district_from_address(joined_addr)

            if guessed_district and not normalized.get("district"):
                normalized["district"] = guessed_district
            if guessed_city and not normalized.get("city"):
                normalized["city"] = guessed_city

        item["_city"] = normalized.get("city")
        item["_district"] = normalized.get("district")
        result.append(item)

    return result


def annotate_admin_areas(
    bakeries: List[Dict[str, Any]],
    debug: bool = False,
) -> List[Dict[str, Any]]:
    annotated = annotate_admin_areas_to_bakeries(bakeries)

    if isinstance(bakeries, list):
        bakeries[:] = annotated

    if debug:
        print_annotation_summary(bakeries)

    return bakeries


def print_annotation_summary(bakeries: List[Dict[str, Any]]) -> None:
    city_counts = Counter()
    district_counts = Counter()

    for b in bakeries:
        if _safe_str(b.get("_city")):
            city_counts[_safe_str(b.get("_city"))] += 1
        if _safe_str(b.get("_district")):
            district_counts[_safe_str(b.get("_district"))] += 1

    print(f"📍 city 어노테이션 결과 상위: {city_counts.most_common(15)}")
    print(f"📍 district 어노테이션 결과 상위: {district_counts.most_common(20)}")

    sample_unknown = []
    for b in bakeries:
        if not _safe_str(b.get("_city")):
            sample_unknown.append({
                "name": _safe_str(b.get("name") or b.get("bakery_name")),
                "address_candidates": _address_candidates(b),
                "keys": list(b.keys())[:40],
            })
        if len(sample_unknown) >= 5:
            break

    if sample_unknown:
        print("⚠️ _city 미어노테이션 샘플 5개:")
        for item in sample_unknown:
            print(item)

def _normalize_loc_city(city: Any) -> str:
    return normalize_city(_safe_str(city)) or _safe_str(city)


def _normalize_loc_district(district: Any, city: Any = "") -> str:
    city_norm = normalize_city(_safe_str(city)) if _safe_str(city) else None
    return normalize_district(_safe_str(district), city=city_norm) or _safe_str(district)


def _extract_dong_from_loc_filter(loc_filter: LocationFilter) -> str:
    dong = _safe_str(getattr(loc_filter, "dong", None))
    if dong:
        return dong
    return _safe_str(getattr(loc_filter, "name", None))


def _build_bakery_address_blob(bakery: Dict[str, Any]) -> str:
    return " ".join(_address_candidates(bakery)).strip()


def _extract_bakery_admin_fields(bakery: Dict[str, Any]) -> Tuple[str, str]:
    city = _safe_str(bakery.get("_city") or bakery.get("city"))
    district = _safe_str(bakery.get("_district") or bakery.get("district"))

    if city or district:
        normalized = normalize_admin_pair(city=city, district=district)
        return normalized.get("city") or "", normalized.get("district") or ""

    addr_blob = _build_bakery_address_blob(bakery)
    if addr_blob:
        city2, district2 = _extract_city_district_from_address(addr_blob)
        if city2 or district2:
            return city2, district2

    return "", ""


def _resolve_dong_loc_filter(loc_filter: LocationFilter) -> LocationFilter:
    """
    kind='dong' 이고 district가 비어 있으면 Kakao 검색으로 district를 보강한다.
    실패하면 원본 그대로 반환.
    """
    if not loc_filter or _safe_str(getattr(loc_filter, "kind", "")).lower() != "dong":
        return loc_filter

    current_district = _safe_str(getattr(loc_filter, "district", None))
    if current_district:
        return loc_filter

    city = _normalize_loc_city(getattr(loc_filter, "city", None))
    dong = _extract_dong_from_loc_filter(loc_filter)

    if not city or not dong:
        return loc_filter

    query = f"{city} {dong}"
    place = _kakao_keyword_search_detail(query)
    kakao_city = _normalize_loc_city(place.get("city"))
    kakao_district = _normalize_loc_district(place.get("district"), city=kakao_city or city)

    if kakao_district:
        logger.info(
            "[DongDistrictResolve] success | query=%s | city=%s | dong=%s | district=%s",
            query,
            city,
            dong,
            kakao_district,
        )
        return LocationFilter(
            kind="dong",
            city=kakao_city or city,
            district=kakao_district,
            name=dong,
            lat=getattr(loc_filter, "lat", None),
            lon=getattr(loc_filter, "lon", None),
            radius_km=getattr(loc_filter, "radius_km", None),
        )

    logger.info(
        "[DongDistrictResolve] failed | query=%s | city=%s | dong=%s",
        query,
        city,
        dong,
    )
    return loc_filter


def filter_bakeries_by_location(bakeries: List[Dict[str, Any]], loc_filter: LocationFilter) -> List[Dict[str, Any]]:
    if not loc_filter:
        return bakeries

    resolved_filter = _resolve_dong_loc_filter(loc_filter)

    kind = _safe_str(getattr(resolved_filter, "kind", "")).lower()
    target_city = _normalize_loc_city(getattr(resolved_filter, "city", None))
    target_district = _normalize_loc_district(
        getattr(resolved_filter, "district", None),
        city=target_city,
    )
    target_dong = _extract_dong_from_loc_filter(resolved_filter)
    point_lat = _safe_float(getattr(resolved_filter, "lat", None), 0.0)
    point_lon = _safe_float(getattr(resolved_filter, "lon", None), 0.0)
    radius_km = _safe_float(getattr(resolved_filter, "radius_km", None), 0.0)

    logger.info(
        "🔍 [FilterDebug] Target: city=%s, district=%s, dong=%s, kind=%s, lat=%s, lon=%s, radius_km=%s",
        target_city,
        target_district,
        target_dong,
        kind,
        point_lat,
        point_lon,
        radius_km,
    )

    matched: List[Dict[str, Any]] = []
    samples: List[Dict[str, Any]] = []

    for bakery in bakeries:
        bakery_name = _safe_str(bakery.get("name") or bakery.get("bakery_name") or "Unknown")
        bakery_city, bakery_district = _extract_bakery_admin_fields(bakery)
        addr_blob = _build_bakery_address_blob(bakery)

        city_ok = False
        if not target_city:
            city_ok = True
        else:
            city_ok = (
                bakery_city == target_city
                or target_city in addr_blob
            )

        # kind=point는 좌표 매칭이 우선 — city_ok 실패해도 좌표 검사를 먼저 시도
        # (pgvector 결과에 주소 필드가 없어도 좌표가 있으면 통과)
        if not city_ok and kind != "point":
            continue

        is_match = False
        point_distance_km: Optional[float] = None

        if kind == "city":
            is_match = True
        elif kind == "district":
            district_ok = False
            if not target_district:
                district_ok = True
            else:
                district_ok = (
                    bakery_district == target_district
                    or target_district in addr_blob
                )
            is_match = district_ok
        elif kind == "dong":
            district_ok = True
            if target_district:
                district_ok = (
                    bakery_district == target_district
                    or target_district in addr_blob
                )

            dong_ok = False
            if target_dong:
                dong_ok = target_dong in addr_blob

            is_match = district_ok and dong_ok
        elif kind == "point":
            bakery_lat = _safe_float(bakery.get("latitude", bakery.get("lat", bakery.get("y"))), 0.0)
            bakery_lon = _safe_float(bakery.get("longitude", bakery.get("lng", bakery.get("lon", bakery.get("x")))), 0.0)
            if point_lat and point_lon and bakery_lat and bakery_lon:
                # 좌표 반경 검사 (city_ok 무관)
                point_distance_km = haversine_distance_km(point_lat, point_lon, bakery_lat, bakery_lon)
                effective_radius = radius_km if radius_km > 0 else 2.0
                if point_distance_km <= effective_radius:
                    bakery["_point_distance_km"] = round(point_distance_km, 3)
                    is_match = True
            else:
                # 좌표 없을 때 city/district fallback
                is_match = city_ok
        else:
            is_match = True

        if is_match:
            matched.append(bakery)
            if len(samples) < 10:
                sample = {
                    "name": bakery_name,
                    "city": bakery_city,
                    "district": bakery_district,
                    "address": addr_blob,
                }
                if point_distance_km is not None:
                    sample["distance_km"] = round(point_distance_km, 3)
                samples.append(sample)

    if kind == "dong" and not matched:
        logger.warning(
            "[FilterFallback] dong filter 0건 -> fallback to district/city | city=%s district=%s dong=%s",
            target_city, target_district, target_dong
        )

        relaxed: List[Dict[str, Any]] = []
        relaxed_samples: List[Dict[str, Any]] = []
        for bakery in bakeries:
            bakery_name = _safe_str(bakery.get("name") or bakery.get("bakery_name") or "Unknown")
            bakery_city, bakery_district = _extract_bakery_admin_fields(bakery)
            addr_blob = _build_bakery_address_blob(bakery)

            city_ok = (not target_city) or bakery_city == target_city or target_city in addr_blob
            if not city_ok:
                continue

            if target_district:
                district_ok = bakery_district == target_district or target_district in addr_blob
                if district_ok:
                    relaxed.append(bakery)
                    if len(relaxed_samples) < 10:
                        relaxed_samples.append({
                            "name": bakery_name,
                            "city": bakery_city,
                            "district": bakery_district,
                            "address": addr_blob,
                        })
            else:
                relaxed.append(bakery)
                if len(relaxed_samples) < 10:
                    relaxed_samples.append({
                        "name": bakery_name,
                        "city": bakery_city,
                        "district": bakery_district,
                        "address": addr_blob,
                    })

        logger.info("✅ [FilterFallbackResult] %d개 중 %d개 매칭 성공", len(bakeries), len(relaxed))
        if relaxed_samples:
            logger.info("[FilterFallbackResult] matched_samples=%s", relaxed_samples)
        return relaxed

    logger.info("✅ [FilterResult] %d개 중 %d개 매칭 성공", len(bakeries), len(matched))
    if samples:
        logger.info("[FilterResult] matched_samples=%s", samples)

    return matched



def build_kakao_route_url(
    mode: str,
    start_name: str,
    start_lat: float,
    start_lon: float,
    end_name: str,
    end_lat: float,
    end_lon: float,
) -> str:
    """
    카카오맵 길찾기 URL 생성.
    mode:
      - "walk"    : 도보
      - "car"     : 자동차
      - "traffic" : 대중교통(카카오맵 기본 길찾기)
    """
    try:
        s_name = quote(str(start_name or "출발지"))
        e_name = quote(str(end_name or "도착지"))

        # Kakao map route URL format
        # map.kakao.com/link/to/도착지,lat,lon
        # map.kakao.com/link/from/출발지,lat,lon/to/도착지,lat,lon
        # mode는 query string으로 붙임
        base = (
            f"https://map.kakao.com/link/from/{s_name},{start_lat},{start_lon}"
            f"/to/{e_name},{end_lat},{end_lon}"
        )

        if mode == "walk":
            return base + "?by=FOOT"
        if mode == "car":
            return base + "?by=CAR"
        if mode == "traffic":
            return base + "?by=PUBLICTRANSIT"

        return base
    except Exception:
        return ""