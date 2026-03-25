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
    DISTRICT_TO_CITIES,
    ALL_DISTRICT_CANDIDATES,
    CITY_PATTERN,
    DISTRICT_PATTERN,
    normalize_city_name,
    normalize_district_name,
    get_city_of_district,
)

logger = logging.getLogger("evenoven.ai.location_module")

KAKAO_REST_API_KEY = (os.getenv("KAKAO_REST_API_KEY") or "").strip()

BASE_DIR = Path(__file__).resolve().parent
SUBWAY_JSON_PATH = BASE_DIR / "daejeon_subway_line1.json"
if not SUBWAY_JSON_PATH.exists():
    SUBWAY_JSON_PATH = BASE_DIR / "data" / "daejeon_subway_line1.json"

DAEJEON_SUBWAY_STATIONS: List[Dict[str, Any]] = []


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

def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return r * c


# --------------------------------------------------
# 내부 문자열 유틸
# --------------------------------------------------

def _safe_str(value: Any) -> str:
    return str(value or "").strip()


def _normalize_city_name(city: str) -> str:
    return normalize_city_name(city) or ""


def _normalize_district_name(district: str) -> str:
    return normalize_district_name(district) or ""


def _address_candidates(bakery: Dict[str, Any]) -> List[str]:
    candidates = [
        bakery.get("road_address"),
        bakery.get("jibun_address"),
        bakery.get("address"),
        bakery.get("addr"),
        bakery.get("full_address"),
        bakery.get("roadAddress"),
        bakery.get("jibunAddress"),
        bakery.get("fullAddress"),
    ]
    return [_safe_str(v) for v in candidates if _safe_str(v)]


def _address_concat(bakery: Dict[str, Any]) -> str:
    return " ".join(_address_candidates(bakery)).strip()


def _contains_whole_admin_token(text: str, token: str) -> bool:
    text = _safe_str(text)
    token = _safe_str(token)
    if not text or not token:
        return False

    pattern = rf"(^|[\s,/\-]){re.escape(token)}($|[\s,/\-])"
    return bool(re.search(pattern, text))


def _find_longest_city_token(text: str) -> str:
    text = _safe_str(text)
    if not text:
        return ""

    candidates = sorted(set(CITY_ALIAS_MAP.keys()) | set(CITY_DISTRICT_MAP.keys()) | set(REGION_CITY_MAP.keys()), key=len, reverse=True)
    for token in candidates:
        if token and _contains_whole_admin_token(text, token):
            return _normalize_city_name(token)
    return ""


def _find_longest_district_token(text: str) -> str:
    text = _safe_str(text)
    if not text:
        return ""

    candidates = sorted(set(DISTRICT_ALIAS_MAP.keys()) | set(ALL_DISTRICT_CANDIDATES), key=len, reverse=True)
    for token in candidates:
        if token and _contains_whole_admin_token(text, token):
            return _normalize_district_name(token)
    return ""


def _extract_city_from_text(text: str) -> str:
    text = _safe_str(text)
    if not text:
        return ""

    found = _find_longest_city_token(text)
    return found or ""


# --------------------------------------------------
# 행정구역 메타데이터 보강
# --------------------------------------------------

def _extract_city_district_from_address(addr: str) -> Tuple[str, str]:
    """
    주소 문자열에서 city / district 추출
    예:
      서울특별시 중구 을지로... -> ("서울", "중구")
      경기도 수원시 영통구 ... -> ("수원시", "영통구")
      충청북도 청주시 흥덕구 ... -> ("청주시", "흥덕구")
      제주특별자치도 제주시 애월읍 ... -> ("제주시", "애월읍")
    """
    addr = _safe_str(addr)
    if not addr:
        return "", ""

    city = _extract_city_from_text(addr)
    district = _find_longest_district_token(addr)

    if district and not city:
        inferred_city = get_city_of_district(district)
        if inferred_city:
            city = inferred_city

    return city, district


def annotate_admin_areas(
    bakeries: List[Dict[str, Any]],
    debug: bool = False,
) -> None:
    for b in bakeries:
        has_city = _safe_str(b.get("_city"))
        has_district = _safe_str(b.get("_district"))
        if has_city and has_district:
            continue

        addr = _address_concat(b)
        city, district = _extract_city_district_from_address(addr)

        if city:
            b["_city"] = city
        if district:
            b["_district"] = district

    if debug:
        city_counts = Counter(_safe_str(b.get("_city")) or "UNKNOWN" for b in bakeries)
        district_counts = Counter(_safe_str(b.get("_district")) or "UNKNOWN" for b in bakeries)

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


# --------------------------------------------------
# Kakao 로컬 API
# --------------------------------------------------

def _kakao_keyword_search(query: str) -> Tuple[str, float, float]:
    api_key = KAKAO_REST_API_KEY
    if not api_key:
        logger.warning(
            "[KakaoLocal] KAKAO_REST_API_KEY 미설정으로 위치 검색을 건너뜁니다. query=%s",
            query,
        )
        return "", 0.0, 0.0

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
            return "", 0.0, 0.0

        place = docs[0]
        y = float(place.get("y", 0.0))
        x = float(place.get("x", 0.0))
        name = place.get("place_name", query)

        return name, y, x

    except Exception:
        logger.warning(
            "[KakaoLocal] 위치 검색 실패. query=%s",
            query,
            exc_info=True,
        )
        return "", 0.0, 0.0


# --------------------------------------------------
# 대전 1호선 역 정보
# --------------------------------------------------

def load_daejeon_subway_stations_from_json() -> List[Dict[str, Any]]:
    stations: List[Dict[str, Any]] = []

    if not SUBWAY_JSON_PATH.exists():
        print(f"⚠️ 지하철 JSON 파일 없음: {SUBWAY_JSON_PATH}")
        return stations

    try:
        with SUBWAY_JSON_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"⚠️ 지하철 JSON 파싱 실패: {e}")
        return stations

    for item in data:
        name = (item.get("station_name") or item.get("name") or "").strip()
        address = (item.get("address") or "").strip()
        if not name:
            continue

        lat = item.get("lat")
        lon = item.get("lon")
        lat_f = lon_f = None

        if lat is not None and lon is not None:
            try:
                lat_f = float(lat)
                lon_f = float(lon)
            except Exception:
                lat_f = lon_f = None

        if lat_f is None or lon_f is None:
            queries = [f"대전 {name}", name]
            if address:
                queries.append(address)

            for q in queries:
                _, y, x = _kakao_keyword_search(q)
                if y != 0.0 and x != 0.0:
                    lat_f = y
                    lon_f = x
                    break

        if lat_f is None or lon_f is None:
            continue

        stations.append(
            {
                "name": name,
                "address": address,
                "lat": float(lat_f),
                "lon": float(lon_f),
            }
        )

    print(f"🚇 대전 1호선 역 데이터 로드: {len(stations)}개")
    return stations


def get_subway_stations() -> List[Dict[str, Any]]:
    global DAEJEON_SUBWAY_STATIONS
    if not DAEJEON_SUBWAY_STATIONS:
        DAEJEON_SUBWAY_STATIONS = load_daejeon_subway_stations_from_json()
    return DAEJEON_SUBWAY_STATIONS


def find_nearest_subway_station(
    lat: float,
    lon: float,
    radius_m: int = 1500,
) -> Tuple[str, float, float]:
    stations = get_subway_stations()
    if not stations:
        return "", 0.0, 0.0

    nearest = None
    min_dist = float("inf")

    for st in stations:
        sy = st.get("lat")
        sx = st.get("lon")
        if sy is None or sx is None:
            continue

        try:
            d = haversine(lat, lon, float(sy), float(sx))
        except Exception:
            continue

        if d < min_dist:
            min_dist = d
            nearest = st

    if nearest is None:
        return "", 0.0, 0.0

    if min_dist * 1000 > radius_m:
        return "", 0.0, 0.0

    return nearest["name"], float(nearest["lat"]), float(nearest["lon"])


# --------------------------------------------------
# Kakao 지도 링크 빌더
# --------------------------------------------------

def build_kakao_place_url(name: str, lat: float, lon: float) -> str:
    if not name or lat is None or lon is None:
        return ""
    qname = quote(name)
    return f"https://map.kakao.com/link/map/{qname},{lat},{lon}"


def build_kakao_route_url(
    mode: str,
    origin_name: str,
    origin_lat: float,
    origin_lon: float,
    dest_name: str,
    dest_lat: float,
    dest_lon: float,
) -> str:
    if not origin_name or not dest_name:
        return ""
    q_origin = quote(origin_name)
    q_dest = quote(dest_name)
    return (
        f"https://map.kakao.com/link/by/{mode}/"
        f"{q_origin},{origin_lat},{origin_lon}/"
        f"{q_dest},{dest_lat},{dest_lon}"
    )


# --------------------------------------------------
# 질의 해석용 행정구역 탐색
# --------------------------------------------------

def _find_explicit_city_and_district(text: str) -> Tuple[str, str]:
    text = _safe_str(text)
    if not text:
        return "", ""

    city = _find_longest_city_token(text)
    district = _find_longest_district_token(text)

    if district and not city:
        inferred_city = get_city_of_district(district)
        if inferred_city:
            city = inferred_city

    # city가 있고 district가 그 city 소속이 아니면 district 무효화
    if city and district:
        city_of_district = get_city_of_district(district)
        if city_of_district and city_of_district != city:
            district = ""

    return city, district


def _match_city(city: str, bakery: Dict[str, Any]) -> bool:
    city = _normalize_city_name(city)
    if not city:
        return True

    b_city = _normalize_city_name(
        bakery.get("_city")
        or bakery.get("city")
        or bakery.get("region")
        or bakery.get("sido")
    )
    if b_city == city:
        return True

    addr = _address_concat(bakery)
    addr_city, _ = _extract_city_district_from_address(addr)
    return addr_city == city


def _match_district(district: str, bakery: Dict[str, Any]) -> bool:
    district = _normalize_district_name(district)
    if not district:
        return True

    b_district = _normalize_district_name(
        bakery.get("_district")
        or bakery.get("district")
        or bakery.get("gu")
        or bakery.get("sigungu")
    )
    if b_district == district:
        return True

    addr = _address_concat(bakery)
    _, addr_district = _extract_city_district_from_address(addr)
    return addr_district == district


# --------------------------------------------------
# 위치 필터 적용
# --------------------------------------------------

def filter_bakeries_by_location(
    bakeries: List[Dict[str, Any]],
    loc_filter: LocationFilter,
) -> List[Dict[str, Any]]:
    if loc_filter is None or getattr(loc_filter, "kind", None) == "none":
        return list(bakeries)

    kind = getattr(loc_filter, "kind", None)

    if kind == "city" and getattr(loc_filter, "city", None):
        city = _normalize_city_name(loc_filter.city)
        return [b for b in bakeries if _match_city(city, b)]

    if kind == "district" and getattr(loc_filter, "district", None):
        city = _normalize_city_name(getattr(loc_filter, "city", None) or "")
        district = _normalize_district_name(getattr(loc_filter, "district", None) or "")

        result: List[Dict[str, Any]] = []
        for b in bakeries:
            if _match_city(city, b) and _match_district(district, b):
                result.append(b)
        return result

    if (
        kind == "point"
        and getattr(loc_filter, "lat", None) is not None
        and getattr(loc_filter, "lon", None) is not None
    ):
        lat0 = loc_filter.lat
        lon0 = loc_filter.lon
        radius_km = getattr(loc_filter, "radius_km", None) or 5.0

        city = _normalize_city_name(getattr(loc_filter, "city", None) or "")
        district = _normalize_district_name(getattr(loc_filter, "district", None) or "")

        result: List[Dict[str, Any]] = []
        for b in bakeries:
            try:
                lat = float(b.get("latitude", 0) or 0)
                lon = float(b.get("longitude", 0) or 0)
            except Exception:
                continue

            if lat == 0 and lon == 0:
                continue

            dist = haversine(lat0, lon0, lat, lon)
            if dist <= radius_km:
                if _match_city(city, b) and _match_district(district, b):
                    result.append(b)

        return result

    return list(bakeries)


# --------------------------------------------------
# 사용자 질의에서 위치 파싱
# --------------------------------------------------

def extract_location_from_query(query: str) -> Tuple[LocationFilter, List[str]]:
    """
    우선순위
    1) 역/행정구역 + '근처' -> point
    2) city + district -> district
    3) district만 (유일 district면 city 자동 확정)
    4) city만 -> city
    5) 아무것도 없으면 kind='none'
    """
    logs: List[str] = []
    text = _safe_str(query)

    detected_city, detected_district = _find_explicit_city_and_district(text)

    m_station_near = re.search(r"([가-힣0-9A-Za-z]+역)\s*근처", text)
    if m_station_near:
        name = _safe_str(m_station_near.group(1))
        kakao_query = f"{detected_city} {name}".strip() if detected_city else name
        place, lat, lon = _kakao_keyword_search(kakao_query)
        if lat != 0.0 and lon != 0.0:
            logs.append(
                f"   📍 Kakao 위치 인식: '{place}' → lat={lat}, lon={lon}"
                + (f", city={detected_city}" if detected_city else "")
            )
            return (
                LocationFilter(
                    kind="point",
                    lat=lat,
                    lon=lon,
                    radius_km=1.3,
                    city=detected_city or None,
                    district=detected_district or None,
                ),
                logs,
            )
        logs.append(f"   ⚠️ Kakao 위치 검색 실패: '{kakao_query}'")

    m_area_near = re.search(r"([가-힣0-9A-Za-z]+(?:구|군|시|읍|면|동))\s*근처", text)
    if m_area_near:
        area_name = _safe_str(m_area_near.group(1))
        area_city = _normalize_city_name(area_name)
        area_district = _normalize_district_name(area_name)

        search_city = detected_city
        search_district = detected_district

        if area_city:
            search_city = area_city
            search_district = ""
        elif area_district:
            if not search_city:
                search_city = get_city_of_district(area_district) or ""
            search_district = area_district

        kakao_query = " ".join(x for x in [search_city, area_district or area_city or area_name] if x).strip()
        place, lat, lon = _kakao_keyword_search(kakao_query)
        if lat != 0.0 and lon != 0.0:
            logs.append(
                f"   📍 Kakao 위치 인식: '{place}' → lat={lat}, lon={lon}"
                + (f", city={search_city}" if search_city else "")
            )
            return (
                LocationFilter(
                    kind="point",
                    lat=lat,
                    lon=lon,
                    radius_km=1.3,
                    city=search_city or None,
                    district=search_district or None,
                ),
                logs,
            )
        logs.append(f"   ⚠️ Kakao 위치 검색 실패: '{kakao_query}'")

    m_station = re.search(r"([가-힣0-9A-Za-z]+역)", text)
    if m_station:
        name = _safe_str(m_station.group(1))
        kakao_query = f"{detected_city} {name}".strip() if detected_city else name
        place, lat, lon = _kakao_keyword_search(kakao_query)
        if lat != 0.0 and lon != 0.0:
            logs.append(
                f"   📍 Kakao 위치 인식: '{place}' → lat={lat}, lon={lon}"
                + (f", city={detected_city}" if detected_city else "")
            )
            return (
                LocationFilter(
                    kind="point",
                    lat=lat,
                    lon=lon,
                    radius_km=1.3,
                    city=detected_city or None,
                    district=detected_district or None,
                ),
                logs,
            )
        logs.append(f"   ⚠️ Kakao 위치 검색 실패: '{kakao_query}'")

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
        inferred_city = get_city_of_district(detected_district)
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
        LocationFilter(
            kind="none",
        ),
        logs,
    )