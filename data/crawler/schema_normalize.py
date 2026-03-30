from __future__ import annotations

from typing import Any, Dict

FINAL_PLACE_FIELDS = [
    "name",
    "category",
    "district",
    "road_address",
    "jibun_address",
    "phone",
    "business_hours_raw",
    "kakao_rate",
    "naver_rate",
    "lat",
    "lng",
    "waiting",
    "keyword",
]


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_lat_lng(record: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(record)
    lat = out.get("lat", out.get("latitude"))
    lng = out.get("lng", out.get("longitude"))
    out["lat"] = _to_float(lat)
    out["lng"] = _to_float(lng)
    return out


def normalize_place(payload: Dict[str, Any]) -> Dict[str, Any]:
    payload = normalize_lat_lng(payload)
    normalized: Dict[str, Any] = {k: None for k in FINAL_PLACE_FIELDS}
    normalized.update(
        {
            "name": payload.get("name"),
            "category": payload.get("category"),
            "district": payload.get("district"),
            "road_address": payload.get("road_address"),
            "jibun_address": payload.get("jibun_address"),
            "phone": payload.get("phone"),
            "business_hours_raw": payload.get("business_hours_raw"),
            "kakao_rate": payload.get("kakao_rate"),
            "naver_rate": payload.get("naver_rate"),
            "lat": payload.get("lat"),
            "lng": payload.get("lng"),
            "waiting": payload.get("waiting"),
            "keyword": payload.get("keyword"),
        }
    )
    return normalized
