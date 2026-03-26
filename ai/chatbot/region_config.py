from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

BASE_DIR = Path(__file__).resolve().parent
REGION_DATA_PATH = BASE_DIR / "region_data.json"

# 접미사 제거용
ADMIN_SUFFIXES: Tuple[str, ...] = (
    "특별자치도",
    "특별자치시",
    "특별시",
    "광역시",
    "자치시",
    "자치도",
    "출장소",
    "시",
    "군",
    "구",
    "읍",
    "면",
    "동",
    "리",
)


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _strip_admin_suffix(name: str) -> str:
    text = _clean_text(name)
    if not text:
        return text

    for suffix in ADMIN_SUFFIXES:
        if text.endswith(suffix) and len(text) > len(suffix):
            return text[: -len(suffix)]
    return text


def _put_alias(alias_map: Dict[str, str], alias: str, canonical: str) -> None:
    alias = _clean_text(alias)
    canonical = _clean_text(canonical)
    if not alias or not canonical:
        return
    alias_map.setdefault(alias, canonical)


def _expand_single_alias_map(seed_map: Dict[str, str]) -> Dict[str, str]:
    """
    예)
    강릉시 -> 강릉시
    강릉   -> 강릉시
    대전광역시 -> 대전
    대전 -> 대전
    """
    result: Dict[str, str] = {}

    for raw_alias, canonical in (seed_map or {}).items():
        raw_alias = _clean_text(raw_alias)
        canonical = _clean_text(canonical)
        if not raw_alias or not canonical:
            continue

        _put_alias(result, raw_alias, canonical)
        _put_alias(result, _strip_admin_suffix(raw_alias), canonical)
        _put_alias(result, canonical, canonical)
        _put_alias(result, _strip_admin_suffix(canonical), canonical)

    return result


def _expand_multi_alias_map(seed_map: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """
    모호한 별칭 처리를 위한 멀티 alias map.
    예)
    성산 -> [성산구, 성산읍]
    """
    result: Dict[str, List[str]] = {}

    for raw_alias, canonicals in (seed_map or {}).items():
        raw_alias = _clean_text(raw_alias)
        if not raw_alias:
            continue

        cleaned_canonicals = []
        for item in canonicals or []:
            item = _clean_text(item)
            if item:
                cleaned_canonicals.append(item)

        if not cleaned_canonicals:
            continue

        candidate_aliases = {
            raw_alias,
            _strip_admin_suffix(raw_alias),
        }

        for canonical in cleaned_canonicals:
            candidate_aliases.add(canonical)
            candidate_aliases.add(_strip_admin_suffix(canonical))

        for alias in candidate_aliases:
            alias = _clean_text(alias)
            if not alias:
                continue
            bucket = result.setdefault(alias, [])
            for canonical in cleaned_canonicals:
                if canonical not in bucket:
                    bucket.append(canonical)

    return result


def _build_region_alias_map(
    region_alias_map: Dict[str, str],
    region_city_map: Dict[str, List[str]],
) -> Dict[str, str]:
    merged: Dict[str, str] = dict(region_alias_map or {})

    for region in (region_city_map or {}).keys():
        region = _clean_text(region)
        if not region:
            continue
        merged.setdefault(region, region)
        merged.setdefault(_strip_admin_suffix(region), region)

    return _expand_single_alias_map(merged)


def _build_city_alias_map(
    region_city_map: Dict[str, List[str]],
    seed_city_alias_map: Dict[str, str],
) -> Dict[str, str]:
    merged: Dict[str, str] = dict(seed_city_alias_map or {})

    for region, cities in (region_city_map or {}).items():
        region = _clean_text(region)

        # 광역시는 city처럼도 많이 들어오므로 region 자체도 city alias로 허용
        if region:
            merged.setdefault(region, region)
            merged.setdefault(_strip_admin_suffix(region), region)

        for city in cities or []:
            city = _clean_text(city)
            if not city:
                continue
            merged.setdefault(city, city)
            merged.setdefault(_strip_admin_suffix(city), city)

    return _expand_single_alias_map(merged)


def _build_district_alias_maps(
    city_district_map: Dict[str, List[str]],
    seed_district_alias_map: Dict[str, str],
) -> Tuple[Dict[str, str], Dict[str, List[str]]]:
    """
    1) district_alias_map: 단일 후보만 있는 경우 빠른 매핑
    2) district_alias_multi_map: 모호한 별칭(예: 성산) 처리
    """
    alias_candidates: Dict[str, Set[str]] = {}

    def add_candidate(alias: str, canonical: str) -> None:
        alias = _clean_text(alias)
        canonical = _clean_text(canonical)
        if not alias or not canonical:
            return
        alias_candidates.setdefault(alias, set()).add(canonical)

    for raw_alias, canonical in (seed_district_alias_map or {}).items():
        raw_alias = _clean_text(raw_alias)
        canonical = _clean_text(canonical)
        if not raw_alias or not canonical:
            continue

        for alias in {
            raw_alias,
            _strip_admin_suffix(raw_alias),
            canonical,
            _strip_admin_suffix(canonical),
        }:
            add_candidate(alias, canonical)

    for _, districts in (city_district_map or {}).items():
        for district in districts or []:
            district = _clean_text(district)
            if not district:
                continue

            for alias in {
                district,
                _strip_admin_suffix(district),
            }:
                add_candidate(alias, district)

    single_map: Dict[str, str] = {}
    multi_seed: Dict[str, List[str]] = {}

    for alias, canonical_set in alias_candidates.items():
        canonicals = sorted(canonical_set)
        if len(canonicals) == 1:
            single_map[alias] = canonicals[0]
        else:
            multi_seed[alias] = canonicals

    multi_map = _expand_multi_alias_map(multi_seed)
    return single_map, multi_map


def _build_city_to_region_map(region_city_map: Dict[str, List[str]]) -> Dict[str, str]:
    result: Dict[str, str] = {}

    for region, cities in (region_city_map or {}).items():
        region = _clean_text(region)
        if not region:
            continue

        # 광역시/특별시 계열은 자기 자신도 city처럼 쓰일 수 있음
        result.setdefault(region, region)

        for city in cities or []:
            city = _clean_text(city)
            if city:
                result[city] = region

    return result


def _build_district_to_city_map(
    city_district_map: Dict[str, List[str]],
    seed_district_to_city_map: Dict[str, str],
) -> Dict[str, str]:
    result: Dict[str, str] = dict(seed_district_to_city_map or {})

    for city, districts in (city_district_map or {}).items():
        city = _clean_text(city)
        if not city:
            continue

        for district in districts or []:
            district = _clean_text(district)
            if district and district not in result:
                result[district] = city

    return result


def load_region_config(path: Path = REGION_DATA_PATH) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    region_city_map: Dict[str, List[str]] = raw.get("region_city_map", {}) or {}
    city_district_map: Dict[str, List[str]] = raw.get("city_district_map", {}) or {}

    region_alias_map = _build_region_alias_map(
        raw.get("region_alias_map", {}) or {},
        region_city_map,
    )

    city_alias_map = _build_city_alias_map(
        region_city_map,
        raw.get("city_alias_map", {}) or {},
    )

    district_alias_map, district_alias_multi_map = _build_district_alias_maps(
        city_district_map,
        raw.get("district_alias_map", {}) or {},
    )

    city_to_region_map = _build_city_to_region_map(region_city_map)
    district_to_city_map = _build_district_to_city_map(
        city_district_map,
        raw.get("district_to_city_map", {}) or {},
    )

    return {
        "region_alias_map": region_alias_map,
        "region_city_map": region_city_map,
        "city_district_map": city_district_map,
        "city_alias_map": city_alias_map,
        "district_alias_map": district_alias_map,
        "district_alias_multi_map": district_alias_multi_map,
        "district_to_city_map": district_to_city_map,
        "city_to_region_map": city_to_region_map,
    }


REGION_CONFIG = load_region_config()

REGION_ALIAS_MAP: Dict[str, str] = REGION_CONFIG["region_alias_map"]
REGION_CITY_MAP: Dict[str, List[str]] = REGION_CONFIG["region_city_map"]
CITY_DISTRICT_MAP: Dict[str, List[str]] = REGION_CONFIG["city_district_map"]
CITY_ALIAS_MAP: Dict[str, str] = REGION_CONFIG["city_alias_map"]
DISTRICT_ALIAS_MAP: Dict[str, str] = REGION_CONFIG["district_alias_map"]
DISTRICT_ALIAS_MULTI_MAP: Dict[str, List[str]] = REGION_CONFIG["district_alias_multi_map"]
DISTRICT_TO_CITY_MAP: Dict[str, str] = REGION_CONFIG["district_to_city_map"]
CITY_TO_REGION_MAP: Dict[str, str] = REGION_CONFIG["city_to_region_map"]


def normalize_region(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    value = _clean_text(value)
    return REGION_ALIAS_MAP.get(value) or REGION_ALIAS_MAP.get(_strip_admin_suffix(value))


def normalize_city(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    value = _clean_text(value)
    return CITY_ALIAS_MAP.get(value) or CITY_ALIAS_MAP.get(_strip_admin_suffix(value))


def normalize_district(
    value: Optional[str],
    city: Optional[str] = None,
) -> Optional[str]:
    if not value:
        return None

    value = _clean_text(value)

    # 단일 매핑 먼저
    direct = DISTRICT_ALIAS_MAP.get(value) or DISTRICT_ALIAS_MAP.get(_strip_admin_suffix(value))
    if direct:
        return direct

    # 모호한 별칭은 city 문맥으로 해소
    candidates = DISTRICT_ALIAS_MULTI_MAP.get(value) or DISTRICT_ALIAS_MULTI_MAP.get(_strip_admin_suffix(value))
    if not candidates:
        return None

    normalized_city = normalize_city(city) if city else None
    if normalized_city:
        for candidate in candidates:
            if DISTRICT_TO_CITY_MAP.get(candidate) == normalized_city:
                return candidate

    return candidates[0]


def infer_city_from_district(district: Optional[str]) -> Optional[str]:
    normalized_district = normalize_district(district)
    if not normalized_district:
        return None
    return DISTRICT_TO_CITY_MAP.get(normalized_district)


def infer_region_from_city(city: Optional[str]) -> Optional[str]:
    normalized_city = normalize_city(city)
    if not normalized_city:
        return None

    # 광역시/특별시는 자기 자신이 region인 경우가 많음
    if normalized_city in REGION_CITY_MAP:
        return normalized_city

    return CITY_TO_REGION_MAP.get(normalized_city)


def normalize_admin_pair(
    region: Optional[str] = None,
    city: Optional[str] = None,
    district: Optional[str] = None,
) -> Dict[str, Optional[str]]:
    nr = normalize_region(region)
    nc = normalize_city(city)
    nd = normalize_district(district, city=nc)

    if nd and not nc:
        nc = infer_city_from_district(nd)

    if nc and not nr:
        nr = infer_region_from_city(nc)

    if nr and not nc and nr in REGION_CITY_MAP:
        # "서울", "대전" 같은 광역 단위는 city처럼도 사용 가능
        nc = nr

    return {
        "region": nr,
        "city": nc,
        "district": nd,
    }


def get_all_region_tokens() -> List[str]:
    return sorted(REGION_ALIAS_MAP.keys(), key=len, reverse=True)


def get_all_city_tokens() -> List[str]:
    return sorted(CITY_ALIAS_MAP.keys(), key=len, reverse=True)


def get_all_district_tokens() -> List[str]:
    tokens = set(DISTRICT_ALIAS_MAP.keys()) | set(DISTRICT_ALIAS_MULTI_MAP.keys())
    return sorted(tokens, key=len, reverse=True)