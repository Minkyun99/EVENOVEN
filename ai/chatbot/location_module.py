from __future__ import annotations

import json
import logging
import math
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote

from copy import deepcopy

import requests

from schemas import LocationFilter, TransportMode

logger = logging.getLogger("evenoven.ai.location_module")

KAKAO_REST_API_KEY = os.getenv("KAKAO_REST_API_KEY", "").strip()

BASE_DIR = Path(__file__).resolve().parent
def _find_subway_json_path() -> Path:
    """subway_transfer_grouped.json 우선, 구버전 파일명 fallback"""
    candidates = [
        BASE_DIR / "subway_transfer_grouped.json",
        BASE_DIR / "data" / "subway_transfer_grouped.json",
        BASE_DIR / "daejeon_subway_line1.json",
        BASE_DIR / "data" / "daejeon_subway_line1.json",
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]

SUBWAY_JSON_PATH = _find_subway_json_path()

DAEJEON_SUBWAY_STATIONS: List[Dict[str, Any]] = []

CITY_ALIASES: Dict[str, List[str]] = {
    "서울": ["서울", "서울시", "서울특별시"],
    "부산": ["부산", "부산시", "부산광역시"],
    "대구": ["대구", "대구시", "대구광역시"],
    "인천": ["인천", "인천시", "인천광역시"],
    "광주": ["광주", "광주시", "광주광역시"],
    "대전": ["대전", "대전시", "대전광역시"],
    "울산": ["울산", "울산시", "울산광역시"],
    "세종": ["세종", "세종시", "세종특별자치시"],
    "경기": ["경기", "경기도"],
    "강원": ["강원", "강원도", "강원특별자치도"],
    "충북": ["충북", "충청북도"],
    "충남": ["충남", "충청남도"],
    "전북": ["전북", "전라북도", "전북특별자치도"],
    "전남": ["전남", "전라남도"],
    "경북": ["경북", "경상북도"],
    "경남": ["경남", "경상남도"],
    "제주": ["제주", "제주도", "제주특별자치도"],
    # 시 단위 도시 — GU_PATTERN이 "청주시"를 district로 오인식하는 것 방지
    "청주시": ["청주시", "청주"],
    "수원시": ["수원시", "수원"],
    "성남시": ["성남시", "성남"],
    "고양시": ["고양시", "고양"],
    "용인시": ["용인시", "용인"],
    "안산시": ["안산시", "안산"],
    "안양시": ["안양시", "안양"],
    "부천시": ["부천시", "부천"],
    "남양주시": ["남양주시", "남양주"],
    "화성시": ["화성시", "화성"],
    "평택시": ["평택시", "평택"],
    "의정부시": ["의정부시", "의정부"],
    "파주시": ["파주시", "파주"],
    "천안시": ["천안시", "천안"],
    "아산시": ["아산시", "아산"],
    "충주시": ["충주시", "충주"],
    "제천시": ["제천시", "제천"],
    "창원시": ["창원시", "창원"],
    "김해시": ["김해시", "김해"],
    "진주시": ["진주시", "진주"],
    "양산시": ["양산시", "양산"],
    "포항시": ["포항시", "포항"],
    "경주시": ["경주시", "경주"],
    "전주시": ["전주시", "전주"],
    "군산시": ["군산시", "군산"],
    "익산시": ["익산시", "익산"],
    "목포시": ["목포시", "목포"],
    "여수시": ["여수시", "여수"],
    "순천시": ["순천시", "순천"],
    "춘천시": ["춘천시", "춘천"],
    "원주시": ["원주시", "원주"],
    "강릉시": ["강릉시", "강릉"],
    "제주시": ["제주시"],
    "서귀포시": ["서귀포시", "서귀포"],
}

DEFAULT_DISTRICT_CANDIDATES = [
    "강남구", "강동구", "강북구", "강서구", "관악구", "광진구", "구로구", "금천구",
    "노원구", "도봉구", "동대문구", "동작구", "마포구", "서대문구", "서초구",
    "성동구", "성북구", "송파구", "양천구", "영등포구", "용산구", "은평구",
    "종로구", "중구", "중랑구",
    "기장군", "해운대구", "수영구", "동래구", "부산진구", "연제구", "남구", "동구",
    "서구", "북구", "사하구", "사상구", "금정구", "강서구", "중구", "영도구",
    "유성구", "대덕구",
]

CITY_PATTERN = re.compile(
    r"(서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주)[ ]*(?:시|도|특별시|광역시|특별자치시|특별자치도)?"
)
GU_PATTERN = re.compile(r"([가-힣0-9]+(?:구|군|시))")
DONG_PATTERN = re.compile(r"([가-힣0-9]+(?:동|읍|면|리))")
STATION_PATTERN = re.compile(r"([가-힣0-9A-Za-z]+역)")
NEARBY_PATTERN = re.compile(
    r"([가-힣0-9A-Za-z·\-\(\)]+(?:역|동|읍|면|리|구|시|터미널|시장|공원|백화점|대학교|대학|병원|호텔|카페거리))\s*(근처|인근|주변)"
)
CENTER_PATTERN = re.compile(
    r"([가-힣0-9A-Za-z·\-\(\)]+(?:역|동|읍|면|리|구|시|터미널|시장|공원|백화점|대학교|대학|병원|호텔))\s*(?:에서|으로|중심으로|기준으로)"
)


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _contains_any(text: str, keywords: List[str]) -> bool:
    return any(k and k in text for k in keywords)


def detect_transport_mode(user_query: str) -> Tuple[TransportMode, List[str]]:
    logs: List[str] = []
    q = user_query.replace(" ", "")

    if any(kw in q for kw in ["도보로", "도보를이용", "걸어서", "걸어가", "걷기"]):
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


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def _canonical_city(name: str) -> str:
    name = (name or "").strip()
    for city, aliases in CITY_ALIASES.items():
        if name == city or name in aliases:
            return city
    return name


def _extract_city_district_from_address(addr: str) -> Tuple[str, str]:
    city = ""
    district = ""

    if not addr:
        return city, district

    addr = _normalize_text(addr)

    m_city = CITY_PATTERN.search(addr)
    if m_city:
        city = _canonical_city(m_city.group(1))

    m_gu = GU_PATTERN.search(addr)
    if m_gu:
        district = m_gu.group(1)
    else:
        m_dong = DONG_PATTERN.search(addr)
        if m_dong:
            district = m_dong.group(1)

    return city, district


def annotate_admin_areas(
    bakeries: List[Dict[str, Any]],
    debug: bool = False,
) -> None:
    """
    각 매장에 '_city', '_district' 메타데이터를 채워 넣는다.
    debug 인자는 하위 호환용으로 받되, 현재는 선택적으로만 사용한다.
    """
    updated_count = 0

    for b in bakeries:
        if "_city" in b and "_district" in b:
            continue

        addr = b.get("road_address") or b.get("jibun_address") or ""
        city, district = _extract_city_district_from_address(addr)

        if city:
            b["_city"] = city
        if district:
            b["_district"] = district

        if city or district:
            updated_count += 1

    if debug:
        print(f"📍 annotate_admin_areas 완료 | updated={updated_count} / total={len(bakeries)}")


def _extract_city_candidates(text: str) -> List[str]:
    found: List[str] = []
    for city, aliases in CITY_ALIASES.items():
        if _contains_any(text, aliases) and city not in found:
            found.append(city)
    return found


def _extract_district_candidates(text: str) -> List[str]:
    # CITY_ALIASES에 포함된 토큰(서울시, 부산시, 대전 등)은
    # district가 아닌 city이므로 GU_PATTERN 매칭 결과에서 제외한다.
    # "서울시 강남구" → district=['강남구'] (서울시 제외)
    city_tokens: Set[str] = {alias for aliases in CITY_ALIASES.values() for alias in aliases}

    found = []
    for m in GU_PATTERN.finditer(text):
        val = m.group(1).strip()
        if val in city_tokens:
            continue
        if val not in found:
            found.append(val)
    for dist in DEFAULT_DISTRICT_CANDIDATES:
        if dist in text and dist not in found:
            found.append(dist)
    return found


def _extract_dong_candidates(text: str) -> List[str]:
    found = []
    for m in DONG_PATTERN.finditer(text):
        val = m.group(1).strip()
        if val not in found:
            found.append(val)
    return found


def _radius_by_transport(text: str, anchor: str) -> float:
    no_space = text.replace(" ", "")
    if any(k in no_space for k in ["도보", "걸어서", "걷기"]):
        return 1.2 if "역" in anchor else 1.0
    if "자차" in no_space or "운전" in no_space or "자동차" in no_space:
        return 4.5
    if any(k in no_space for k in ["대중교통", "지하철", "버스", "전철"]):
        return 2.5
    return 1.8 if "역" in anchor else 1.5


def _kakao_headers() -> Dict[str, str]:
    return {"Authorization": f"KakaoAK {KAKAO_REST_API_KEY}"}


def _safe_float(value: Any) -> float:
    try:
        return float(value)
    except Exception:
        return 0.0


def _parse_kakao_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    address = _normalize_text(doc.get("address_name") or "")
    road_address = _normalize_text(doc.get("road_address_name") or "")
    merged_addr = _normalize_text(f"{road_address} {address}")
    city, district = _extract_city_district_from_address(merged_addr)
    return {
        "place_name": _normalize_text(doc.get("place_name") or ""),
        "address_name": address,
        "road_address_name": road_address,
        "city": city,
        "district": district,
        "lat": _safe_float(doc.get("y")),
        "lon": _safe_float(doc.get("x")),
        "category_name": _normalize_text(doc.get("category_name") or ""),
        "place_url": doc.get("place_url") or "",
    }


def _kakao_keyword_search_candidates(query: str, size: int = 5) -> List[Dict[str, Any]]:
    if not KAKAO_REST_API_KEY:
        logger.warning("[KakaoLocal] KAKAO_REST_API_KEY 미설정 | query=%s", query)
        return []

    url = "https://dapi.kakao.com/v2/local/search/keyword.json"
    try:
        resp = requests.get(
            url,
            headers=_kakao_headers(),
            params={"query": query, "size": size},
            timeout=5,
        )
        resp.raise_for_status()
        data = resp.json()
        docs = data.get("documents", []) or []
        return [_parse_kakao_doc(doc) for doc in docs]
    except Exception as e:
        logger.warning("[KakaoLocal] keyword search failed | query=%s | error=%s", query, e)
        return []


def _kakao_address_search_candidates(query: str, size: int = 5) -> List[Dict[str, Any]]:
    if not KAKAO_REST_API_KEY:
        return []

    url = "https://dapi.kakao.com/v2/local/search/address.json"
    try:
        resp = requests.get(
            url,
            headers=_kakao_headers(),
            params={"query": query, "size": size},
            timeout=5,
        )
        resp.raise_for_status()
        data = resp.json()
        docs = data.get("documents", []) or []
        parsed: List[Dict[str, Any]] = []
        for doc in docs:
            road = doc.get("road_address") or {}
            addr = doc.get("address") or {}
            lat = _safe_float((road or {}).get("y") or (addr or {}).get("y"))
            lon = _safe_float((road or {}).get("x") or (addr or {}).get("x"))
            merged_addr = _normalize_text(
                f"{(road or {}).get('address_name') or ''} {(addr or {}).get('address_name') or ''}"
            )
            city, district = _extract_city_district_from_address(merged_addr)
            parsed.append(
                {
                    "place_name": _normalize_text((road or {}).get("building_name") or query),
                    "address_name": _normalize_text((addr or {}).get("address_name") or ""),
                    "road_address_name": _normalize_text((road or {}).get("address_name") or ""),
                    "city": city,
                    "district": district,
                    "lat": lat,
                    "lon": lon,
                    "category_name": "",
                    "place_url": "",
                }
            )
        return parsed
    except Exception as e:
        logger.warning("[KakaoLocal] address search failed | query=%s | error=%s", query, e)
        return []


def _score_kakao_candidate(query: str, candidate: Dict[str, Any], anchor: Optional[str] = None) -> float:
    q = _normalize_text(query)
    place_name = candidate.get("place_name", "")
    road = candidate.get("road_address_name", "")
    addr = candidate.get("address_name", "")
    merged = _normalize_text(f"{place_name} {road} {addr}")
    score = 0.0

    if anchor:
        if place_name == anchor:
            score += 100.0
        if anchor and anchor in place_name:
            score += 80.0
        if anchor and anchor in merged:
            score += 40.0
        if anchor.endswith("역") and "지하철" in candidate.get("category_name", ""):
            score += 20.0

    for city in _extract_city_candidates(q):
        if candidate.get("city") == city:
            score += 15.0
        elif city in merged:
            score += 8.0

    for district in _extract_district_candidates(q):
        if candidate.get("district") == district:
            score += 12.0
        elif district in merged:
            score += 6.0

    for dong in _extract_dong_candidates(q):
        if dong in merged:
            score += 10.0

    if q and q in merged:
        score += 20.0

    if place_name and len(place_name) <= 20:
        score += 1.0

    return score


def _choose_best_kakao_candidate(
    query: str,
    candidates: List[Dict[str, Any]],
    anchor: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if not candidates:
        return None

    scored = sorted(
        candidates,
        key=lambda c: _score_kakao_candidate(query, c, anchor=anchor),
        reverse=True,
    )
    top = scored[0]
    logger.info(
        "[KakaoLocal] choose candidate | query=%s | anchor=%s | place_name=%s | city=%s | district=%s | lat=%s | lon=%s",
        query,
        anchor or "",
        top.get("place_name"),
        top.get("city"),
        top.get("district"),
        top.get("lat"),
        top.get("lon"),
    )
    return top


def _kakao_keyword_search(query: str) -> Tuple[str, float, float]:
    candidates = _kakao_keyword_search_candidates(query, size=5)
    best = _choose_best_kakao_candidate(query, candidates)
    if not best:
        return "", 0.0, 0.0
    return best.get("place_name") or query, float(best.get("lat") or 0.0), float(best.get("lon") or 0.0)


def _verify_anchor_match(anchor: str, candidate: Dict[str, Any]) -> bool:
    anchor = _normalize_text(anchor)
    if not anchor:
        return True
    merged = _normalize_text(
        f"{candidate.get('place_name', '')} {candidate.get('road_address_name', '')} {candidate.get('address_name', '')}"
    )
    if anchor == candidate.get("place_name"):
        return True
    if anchor in merged:
        return True
    if anchor.endswith("역") and "역" in candidate.get("place_name", "") and anchor.replace("역", "") in merged:
        return True
    return False


def _build_point_filter(lat: float, lon: float, name: str, radius_km: float) -> LocationFilter:
    return LocationFilter(
        kind="point",
        lat=lat,
        lon=lon,
        radius_km=radius_km,
        name=name,
    )


def _build_district_filter(city: str, district: str) -> LocationFilter:
    return LocationFilter(
        kind="district",
        city=city or None,
        district=district,
        name=district,
    )


def _build_city_filter(city: str) -> LocationFilter:
    return LocationFilter(
        kind="city",
        city=city,
        name=city,
    )


def _build_none_filter() -> LocationFilter:
    return LocationFilter(kind="none", name=None)


def _try_kakao_point_search(
    text: str,
    anchor: str,
    logs: List[str],
    prefer_address_search: bool = False,
) -> Optional[LocationFilter]:
    text = _normalize_text(text)
    anchor = _normalize_text(anchor)
    if not anchor:
        return None

    city_candidates = _extract_city_candidates(text)
    district_candidates = _extract_district_candidates(text)

    # 역 이름 anchor는 단독 쿼리를 맨 앞에 배치
    # "대전역"에서 city="대전"이 prefix로 붙으면 "대전 대전역" → 오염 방지
    is_station = anchor.endswith("역")

    query_candidates: List[str] = []
    if is_station:
        query_candidates.append(anchor)  # 단독 먼저
        for city in city_candidates:
            query_candidates.append(f"{city} {anchor}")
    else:
        for city in city_candidates:
            for district in district_candidates:
                query_candidates.append(f"{city} {district} {anchor}")
            query_candidates.append(f"{city} {anchor}")
        for district in district_candidates:
            query_candidates.append(f"{district} {anchor}")
        query_candidates.append(anchor)

    seen = set()
    dedup_queries = []
    for q in query_candidates:
        q = _normalize_text(q)
        if q and q not in seen:
            dedup_queries.append(q)
            seen.add(q)

    for q in dedup_queries:
        candidates = _kakao_address_search_candidates(q, size=5) if prefer_address_search else []
        candidates += _kakao_keyword_search_candidates(q, size=7)
        best = _choose_best_kakao_candidate(q, candidates, anchor=anchor)
        if not best:
            continue

        if not _verify_anchor_match(anchor, best):
            logger.info(
                "[LocationVerify] reject kakao place | anchor=%s | place_name=%s | query=%s",
                anchor,
                best.get("place_name"),
                q,
            )
            logs.append(
                f"⚠️ Kakao 근처 위치 검증 실패: anchor='{anchor}', query='{q}', "
                f"result=place_name={best.get('place_name')}, city={best.get('city')}, district={best.get('district')}, "
                f"lat={best.get('lat')}, lon={best.get('lon')}"
            )
            continue

        radius = _radius_by_transport(text, anchor)
        logs.append(
            f"📍 Kakao 위치 인식: anchor='{anchor}', place='{best.get('place_name')}', "
            f"city={best.get('city')}, district={best.get('district')}, lat={best.get('lat')}, lon={best.get('lon')}, radius_km={radius}"
        )
        return _build_point_filter(
            lat=float(best.get("lat") or 0.0),
            lon=float(best.get("lon") or 0.0),
            name=best.get("place_name") or anchor,
            radius_km=radius,
        )

    return None


def load_daejeon_subway_stations_from_json() -> List[Dict[str, Any]]:
    """
    subway_transfer_grouped.json({노선: [역들]}) 또는
    daejeon_subway_line1.json([역들]) 두 구조 모두 지원.
    """
    stations: List[Dict[str, Any]] = []

    if not SUBWAY_JSON_PATH.exists():
        logger.warning("지하철 JSON 파일 없음: %s", SUBWAY_JSON_PATH)
        return stations

    try:
        with SUBWAY_JSON_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        logger.warning("지하철 JSON 파싱 실패: %s", e)
        return stations

    # subway_transfer_grouped.json: {노선명: [역 목록]}
    # daejeon_subway_line1.json: [역 목록]
    if isinstance(data, dict):
        items = []
        for line_name, line_stations in data.items():
            if isinstance(line_stations, list):
                for s in line_stations:
                    if isinstance(s, dict):
                        s = dict(s)
                        s.setdefault("line", line_name)
                        items.append(s)
    elif isinstance(data, list):
        items = data
    else:
        logger.warning("지하철 JSON 구조 불명: %s", type(data))
        return stations

    seen_names: set = set()
    for item in items:
        name = (item.get("station_name") or item.get("name") or "").strip()
        if not name or name in seen_names:
            continue
        seen_names.add(name)

        address = (item.get("address") or "").strip()
        lat = item.get("lat")
        lon = item.get("lon") or item.get("lng")

        lat_f = lon_f = None
        if lat is not None and lon is not None:
            try:
                lat_f = float(lat)
                lon_f = float(lon)
            except Exception:
                lat_f = lon_f = None

        if lat_f is None or lon_f is None:
            for q in [name, address]:
                if not q:
                    continue
                _, y, x = _kakao_keyword_search(q)
                if y != 0.0 and x != 0.0:
                    lat_f, lon_f = y, x
                    break

        if lat_f is None or lon_f is None:
            continue

        stations.append({"name": name, "address": address, "lat": float(lat_f), "lon": float(lon_f)})

    logger.info("🚇 전국 지하철역 데이터 로드: %d개 (파일: %s)", len(stations), SUBWAY_JSON_PATH.name)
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


def build_kakao_place_url(name: str, lat: float, lon: float) -> str:
    if not name or not lat or not lon:
        return ""
    qname = quote(name)
    return f"https://map.kakao.com/link/map/{qname},{lat},{lon}"


def build_kakao_route_url(
    mode: str,
    origin_name: str = "",
    origin_lat: float = 0.0,
    origin_lon: float = 0.0,
    dest_name: str = "",
    dest_lat: float = 0.0,
    dest_lon: float = 0.0,
    *,
    start_name: str = "",
    start_lat: float = 0.0,
    start_lon: float = 0.0,
    end_name: str = "",
    end_lat: float = 0.0,
    end_lon: float = 0.0,
) -> str:
    """
    Kakao 지도 길찾기 URL 생성.
    하위 호환:
      - origin_name/origin_lat/origin_lon + dest_name/dest_lat/dest_lon
      - start_name/start_lat/start_lon + end_name/end_lat/end_lon
    둘 다 지원한다.
    """
    final_origin_name = start_name or origin_name
    final_origin_lat = float(start_lat or origin_lat or 0.0)
    final_origin_lon = float(start_lon or origin_lon or 0.0)

    final_dest_name = end_name or dest_name
    final_dest_lat = float(end_lat or dest_lat or 0.0)
    final_dest_lon = float(end_lon or dest_lon or 0.0)

    if not final_origin_name or not final_dest_name:
        return ""
    if not final_origin_lat or not final_origin_lon or not final_dest_lat or not final_dest_lon:
        return ""

    q_origin = quote(str(final_origin_name))
    q_dest = quote(str(final_dest_name))

    return (
        f"https://map.kakao.com/link/by/{mode}/"
        f"{q_origin},{final_origin_lat},{final_origin_lon}/"
        f"{q_dest},{final_dest_lat},{final_dest_lon}"
    )

def filter_bakeries_by_location(
    bakeries: List[Dict[str, Any]],
    loc_filter: LocationFilter,
) -> List[Dict[str, Any]]:
    if loc_filter is None or loc_filter.kind == "none":
        return list(bakeries)

    kind = loc_filter.kind
    city = (getattr(loc_filter, "city", None) or "").strip()
    district = (getattr(loc_filter, "district", None) or "").strip()
    name = (getattr(loc_filter, "name", None) or "").strip()

    logger.info(
        "🔍 [FilterDebug] Target: city=%s, district=%s, dong=%s, kind=%s, lat=%s, lon=%s, radius_km=%s",
        city,
        district,
        name,
        kind,
        getattr(loc_filter, "lat", 0.0) or 0.0,
        getattr(loc_filter, "lon", 0.0) or 0.0,
        getattr(loc_filter, "radius_km", 0.0) or 0.0,
    )

    if kind == "city" and city:
        result = []
        for b in bakeries:
            c = _canonical_city((b.get("_city") or "").strip())
            addr_concat = _normalize_text((b.get("road_address") or "") + " " + (b.get("jibun_address") or ""))
            if c == city or city in addr_concat:
                result.append(b)
        logger.info("✅ [FilterResult] %d개 중 %d개 매칭 성공", len(bakeries), len(result))
        if result:
            logger.info("[FilterResult] matched_samples=%s", [
                {
                    "name": r.get("name"),
                    "city": r.get("_city") or r.get("city"),
                    "district": r.get("_district") or r.get("district"),
                    "address": _normalize_text((r.get("road_address") or "") + " " + (r.get("jibun_address") or "")),
                }
                for r in result[:10]
            ])
        return result

    if kind == "district" and district:
        result = []
        for b in bakeries:
            d = (b.get("_district") or "").strip()
            addr_concat = _normalize_text((b.get("road_address") or "") + " " + (b.get("jibun_address") or ""))
            if d == district or district in addr_concat:
                if city:
                    c = _canonical_city((b.get("_city") or "").strip())
                    if c and c != city and city not in addr_concat:
                        continue
                result.append(b)
        logger.info("✅ [FilterResult] %d개 중 %d개 매칭 성공", len(bakeries), len(result))
        if result:
            logger.info("[FilterResult] matched_samples=%s", [
                {
                    "name": r.get("name"),
                    "city": r.get("_city") or r.get("city"),
                    "district": r.get("_district") or r.get("district"),
                    "address": _normalize_text((r.get("road_address") or "") + " " + (r.get("jibun_address") or "")),
                }
                for r in result[:10]
            ])
        return result

    if kind == "point" and loc_filter.lat is not None and loc_filter.lon is not None:
        lat0 = float(loc_filter.lat)
        lon0 = float(loc_filter.lon)
        radius_km = float(loc_filter.radius_km or 5.0)

        result = []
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
                result.append(b)

        logger.info("✅ [FilterResult] %d개 중 %d개 매칭 성공", len(bakeries), len(result))
        if result:
            logger.info("[FilterResult] matched_samples=%s", [
                {
                    "name": r.get("name"),
                    "city": r.get("_city") or r.get("city"),
                    "district": r.get("_district") or r.get("district"),
                    "address": _normalize_text((r.get("road_address") or "") + " " + (r.get("jibun_address") or "")),
                }
                for r in result[:10]
            ])
        return result

    return list(bakeries)


def extract_location_from_query(query: str) -> Tuple[LocationFilter, List[str]]:
    logs: List[str] = []
    text = _normalize_text(query)

    if not text:
        logs.append("ℹ️ 위치/행정구역 언급 없음 → 위치 없음")
        return _build_none_filter(), logs

    nearby_match = NEARBY_PATTERN.search(text) or CENTER_PATTERN.search(text)
    if nearby_match:
        anchor = nearby_match.group(1).strip()
        point_filter = _try_kakao_point_search(text, anchor, logs)
        if point_filter is not None:
            return point_filter, logs

        district_candidates = _extract_district_candidates(text)
        city_candidates = _extract_city_candidates(text)
        if district_candidates:
            city = city_candidates[0] if city_candidates else ""
            logs.append(f"📍 근처 anchor 검증 실패 → district 범위 사용: city={city or None}, district={district_candidates[0]}")
            return _build_district_filter(city, district_candidates[0]), logs
        if city_candidates:
            logs.append(f"📍 근처 anchor 검증 실패 → city 범위 사용: city={city_candidates[0]}")
            return _build_city_filter(city_candidates[0]), logs

        logs.append(f"⚠️ Kakao 근처 위치 검색 실패: '{anchor}'")
        logs.append("ℹ️ 근처 anchor가 있으나 범위 fallback 불가 → 위치 없음")
        return _build_none_filter(), logs

    station_match = STATION_PATTERN.search(text)
    if station_match:
        anchor = station_match.group(1).strip()
        point_filter = _try_kakao_point_search(text, anchor, logs)
        if point_filter is not None:
            return point_filter, logs

        district_candidates = _extract_district_candidates(text)
        city_candidates = _extract_city_candidates(text)
        if district_candidates:
            city = city_candidates[0] if city_candidates else ""
            logs.append(f"📍 역 anchor 검증 실패 → district 범위 사용: city={city or None}, district={district_candidates[0]}")
            return _build_district_filter(city, district_candidates[0]), logs
        if city_candidates:
            logs.append(f"📍 역 anchor 검증 실패 → city 범위 사용: city={city_candidates[0]}")
            return _build_city_filter(city_candidates[0]), logs

        logs.append(f"⚠️ Kakao 위치 검색 실패: '{anchor}'")
        return _build_none_filter(), logs

    dong_candidates = _extract_dong_candidates(text)
    if dong_candidates:
        anchor = dong_candidates[0]
        point_filter = _try_kakao_point_search(text, anchor, logs, prefer_address_search=True)
        if point_filter is not None:
            return point_filter, logs

        district_candidates = _extract_district_candidates(text)
        city_candidates = _extract_city_candidates(text)
        if district_candidates:
            city = city_candidates[0] if city_candidates else ""
            logs.append(f"📍 행정구역 기반 검색(범위): city={city or None}, district={district_candidates[0]}")
            return _build_district_filter(city, district_candidates[0]), logs
        if city_candidates:
            logs.append(f"📍 행정구역 기반 검색(범위): city={city_candidates[0]}")
            return _build_city_filter(city_candidates[0]), logs

    district_candidates = _extract_district_candidates(text)
    city_candidates = _extract_city_candidates(text)

    if district_candidates:
        city = city_candidates[0] if city_candidates else ""
        logs.append(f"📍 행정구역 기반 검색(범위): city={city or None}, district={district_candidates[0]}")
        return _build_district_filter(city, district_candidates[0]), logs

    if city_candidates:
        logs.append(f"📍 행정구역 기반 검색(범위): city={city_candidates[0]}")
        return _build_city_filter(city_candidates[0]), logs

    logs.append("ℹ️ 위치/행정구역 언급 없음 → 위치 없음")
    return _build_none_filter(), logs



def filter_bakeries_by_location_with_auto_expand(
    bakeries: List[Dict[str, Any]],
    loc_filter: LocationFilter,
    *,
    min_results: int = 2,
    expand_steps: List[float] | None = None,
    max_radius_km: float = 3.0,
    debug: bool = False,
) -> Tuple[List[Dict[str, Any]], LocationFilter, List[str]]:
    """
    point 기반 필터 결과가 너무 적으면 반경을 단계적으로 자동 확장한다.

    반환:
      - filtered_bakeries
      - actually_used_filter
      - debug_logs

    규칙:
      - point 필터에만 적용
      - 결과가 min_results 이상이면 즉시 종료
      - expand_steps 순서대로 반경 확장
      - max_radius_km 초과 확장은 금지
    """
    logs: List[str] = []

    if loc_filter is None or getattr(loc_filter, "kind", None) != "point":
        filtered = filter_bakeries_by_location(bakeries, loc_filter)
        return filtered, loc_filter, logs

    base_radius = float(getattr(loc_filter, "radius_km", None) or 0.0)
    if base_radius <= 0:
        base_radius = 1.2

    # 기본 확장 단계
    if expand_steps is None:
        # 사용자가 도보 기준으로 요청했을 때도 너무 급격히 넓히지 않도록
        # 점진적으로만 확장
        expand_steps = [
            base_radius,
            base_radius + 0.4,
            base_radius + 0.8,
            base_radius + 1.2,
        ]

    # 중복 제거 + max 제한
    normalized_steps: List[float] = []
    for r in expand_steps:
        rr = round(float(r), 2)
        if rr <= 0:
            continue
        if rr > max_radius_km:
            rr = max_radius_km
        if rr not in normalized_steps:
            normalized_steps.append(rr)

    best_result: List[Dict[str, Any]] = []
    used_filter = deepcopy(loc_filter)

    for radius in normalized_steps:
        current_filter = deepcopy(loc_filter)
        current_filter.radius_km = radius

        current_result = filter_bakeries_by_location(bakeries, current_filter)
        logs.append(
            f"[AutoExpand] kind=point radius_km={radius:.1f} -> matched={len(current_result)}"
        )

        if len(current_result) > len(best_result):
            best_result = current_result
            used_filter = current_filter

        if len(current_result) >= min_results:
            if debug:
                logs.append(
                    f"[AutoExpand] stop: matched >= min_results ({len(current_result)} >= {min_results})"
                )
            return current_result, current_filter, logs

    if debug:
        logs.append(
            f"[AutoExpand] fallback best radius={getattr(used_filter, 'radius_km', None)} matched={len(best_result)}"
        )

    return best_result, used_filter, logs