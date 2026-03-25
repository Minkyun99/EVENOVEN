from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

BASE_DIR = Path(__file__).resolve().parent
REGION_DATA_PATH = BASE_DIR / "region_data.json"


def _safe_str(value: Any) -> str:
    return str(value or "").strip()


def _load_region_data() -> Dict[str, Any]:
    if not REGION_DATA_PATH.exists():
        raise FileNotFoundError(f"region_data.json not found: {REGION_DATA_PATH}")

    with REGION_DATA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


_REGION_DATA = _load_region_data()

REGION_ALIAS_MAP: Dict[str, str] = _REGION_DATA.get("region_alias_map", {})
REGION_CITY_MAP: Dict[str, List[str]] = _REGION_DATA.get("region_city_map", {})
CITY_DISTRICT_MAP: Dict[str, List[str]] = _REGION_DATA.get("city_district_map", {})
CITY_ALIAS_MAP: Dict[str, str] = _REGION_DATA.get("city_alias_map", {})
DISTRICT_ALIAS_MAP: Dict[str, str] = _REGION_DATA.get("district_alias_map", {})
DISTRICT_TO_CITY_MAP: Dict[str, str] = _REGION_DATA.get("district_to_city_map", {})

# 하위 호환용: 기존 코드에서 REGION_DISTRICT_MAP 사용 중이므로 유지
REGION_DISTRICT_MAP: Dict[str, List[str]] = REGION_CITY_MAP

ALL_REGIONS: List[str] = list(REGION_CITY_MAP.keys())
ALL_CITIES: List[str] = list(CITY_DISTRICT_MAP.keys())

# alias -> canonical city
for region in ALL_REGIONS:
    CITY_ALIAS_MAP.setdefault(region, region)

for city in ALL_CITIES:
    CITY_ALIAS_MAP.setdefault(city, city)

# alias -> canonical district
for city, districts in CITY_DISTRICT_MAP.items():
    for district in districts:
        DISTRICT_ALIAS_MAP.setdefault(district, district)

# region -> city 역매핑
CITY_TO_REGION_MAP: Dict[str, str] = {}
for region, cities in REGION_CITY_MAP.items():
    for city in cities:
        CITY_TO_REGION_MAP[city] = region

# district_to_city_map 보정
for city, districts in CITY_DISTRICT_MAP.items():
    for district in districts:
        DISTRICT_TO_CITY_MAP.setdefault(district, city)

# 기존 location_module 하위 호환용
DISTRICT_TO_CITIES: Dict[str, List[str]] = {}
for district, city in DISTRICT_TO_CITY_MAP.items():
    DISTRICT_TO_CITIES.setdefault(district, []).append(city)

ALL_DISTRICT_CANDIDATES: List[str] = sorted(
    DISTRICT_TO_CITY_MAP.keys(),
    key=len,
    reverse=True,
)

ALL_CITY_CANDIDATES: List[str] = sorted(
    set(ALL_REGIONS) | set(ALL_CITIES) | set(CITY_ALIAS_MAP.keys()),
    key=len,
    reverse=True,
)

ALL_REGION_CANDIDATES: List[str] = sorted(
    set(ALL_REGIONS) | set(REGION_ALIAS_MAP.keys()),
    key=len,
    reverse=True,
)

CITY_PATTERN = re.compile(
    "|".join(re.escape(x) for x in ALL_CITY_CANDIDATES if x),
)
DISTRICT_PATTERN = re.compile(
    "|".join(re.escape(x) for x in ALL_DISTRICT_CANDIDATES if x),
)


def normalize_region_name(value: Optional[str]) -> Optional[str]:
    raw = _safe_str(value)
    if not raw:
        return None

    if raw in REGION_ALIAS_MAP:
        return REGION_ALIAS_MAP[raw]

    if raw in REGION_CITY_MAP:
        return raw

    return None


def normalize_city_name(value: Optional[str]) -> Optional[str]:
    raw = _safe_str(value)
    if not raw:
        return None

    if raw in CITY_ALIAS_MAP:
        return CITY_ALIAS_MAP[raw]

    if raw in CITY_TO_REGION_MAP:
        return raw

    # region이 city처럼 들어오는 케이스 허용 (서울, 대전, 부산 등)
    if raw in REGION_CITY_MAP:
        return raw

    return None


def normalize_district_name(value: Optional[str]) -> Optional[str]:
    raw = _safe_str(value)
    if not raw:
        return None

    if raw in DISTRICT_ALIAS_MAP:
        return DISTRICT_ALIAS_MAP[raw]

    if raw in DISTRICT_TO_CITY_MAP:
        return raw

    return None


def get_region_of_city(city: Optional[str]) -> Optional[str]:
    city = normalize_city_name(city)
    if not city:
        return None

    if city in CITY_TO_REGION_MAP:
        return CITY_TO_REGION_MAP[city]

    if city in REGION_CITY_MAP:
        return city

    return None


def get_city_of_district(district: Optional[str]) -> Optional[str]:
    district = normalize_district_name(district)
    if not district:
        return None
    return DISTRICT_TO_CITY_MAP.get(district)


def get_region_of_district(district: Optional[str]) -> Optional[str]:
    city = get_city_of_district(district)
    return get_region_of_city(city)


def get_districts_of_city(city: Optional[str]) -> List[str]:
    city = normalize_city_name(city)
    if not city:
        return []
    return list(CITY_DISTRICT_MAP.get(city, []))


def is_city_in_region(city: Optional[str], region: Optional[str]) -> bool:
    city = normalize_city_name(city)
    region = normalize_region_name(region)
    if not city or not region:
        return False
    return get_region_of_city(city) == region


def is_district_in_city(district: Optional[str], city: Optional[str]) -> bool:
    district = normalize_district_name(district)
    city = normalize_city_name(city)
    if not district or not city:
        return False
    return get_city_of_district(district) == city


def resolve_admin_area(
    region: Optional[str] = None,
    city: Optional[str] = None,
    district: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    입력된 region/city/district를 상호 보정해 canonical 형태로 반환.
    반환 순서: (region, city, district)
    """
    norm_region = normalize_region_name(region)
    norm_city = normalize_city_name(city)
    norm_district = normalize_district_name(district)

    if norm_district and not norm_city:
        norm_city = get_city_of_district(norm_district)

    if norm_city and not norm_region:
        norm_region = get_region_of_city(norm_city)

    if norm_region and norm_city and not is_city_in_region(norm_city, norm_region):
        # region과 city가 충돌하면 city 기준으로 region 보정
        norm_region = get_region_of_city(norm_city)

    if norm_city and norm_district and not is_district_in_city(norm_district, norm_city):
        # city와 district가 충돌하면 district 기준으로 city/region 보정
        norm_city = get_city_of_district(norm_district)
        norm_region = get_region_of_city(norm_city)

    return norm_region, norm_city, norm_district


def iter_all_city_tokens() -> List[str]:
    return list(ALL_CITY_CANDIDATES)


def iter_all_district_tokens() -> List[str]:
    return list(ALL_DISTRICT_CANDIDATES)