from typing import Any, Dict, List, Tuple, Optional
import math
from math import radians, sin, cos, sqrt, atan2

from schemas import TransportMode

EARTH_RADIUS_KM = 6371.0


def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    두 좌표 사이의 대략적인 직선 거리(km).
    """
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)

    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    c = 2 * atan2(sqrt(a), sqrt(1 - a))
    return EARTH_RADIUS_KM * c


def estimate_walk_time_minutes(distance_km: float, walk_speed_kmph: float = 4.0) -> float:
    """
    도보 이동 시간(분) 근사. 기본 보행 속도 4km/h.
    """
    if distance_km <= 0:
        return 0.0
    return (distance_km / walk_speed_kmph) * 60.0


def estimate_transit_time_minutes(distance_km: float, mode: TransportMode) -> float:
    """
    지하철/버스 이동 시간(분)을 단순 직선거리 기반으로 근사.
    """
    if distance_km <= 0:
        return 0.0

    if mode == TransportMode.SUBWAY:
        speed = 30.0
    elif mode == TransportMode.BUS:
        speed = 20.0
    elif mode == TransportMode.TRANSIT_MIXED:
        speed = 25.0
    else:
        speed = 25.0

    return (distance_km / speed) * 60.0


def _safe_int(value: Any, default: int = 0) -> int:
    if value in (None, "", "-", "N/A"):
        return default
    try:
        return int(value)
    except Exception:
        try:
            return int(float(str(value).replace(",", "").strip()))
        except Exception:
            return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    if value in (None, "", "-", "N/A"):
        return default
    try:
        return float(value)
    except Exception:
        try:
            return float(str(value).replace(",", "").strip())
        except Exception:
            return default


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _dedupe_keep_order(items: List[str]) -> List[str]:
    seen = set()
    result: List[str] = []
    for item in items:
        token = str(item or "").strip().strip('"')
        if not token or token in seen:
            continue
        seen.add(token)
        result.append(token)
    return result


def _safe_rating(bakery: Dict[str, Any]) -> float:
    """
    현재 스냅샷 구조에 맞춘 안전 평점 변환 함수.

    우선순위:
    1) bakery["rating"]
    2) bakery["float_rate"]
    3) bakery["text_rate"]
    4) bakery["metadata"]["rating"] / ["float_rate"] / ["text_rate"]

    0~10 스케일 값이 들어오면 2로 나누어 0~5 스케일로 정규화한다.
    값이 없으면 4.0 기본값을 사용한다.
    """
    candidates = [
        bakery.get("rating"),
        bakery.get("float_rate"),
        bakery.get("text_rate"),
    ]

    meta = bakery.get("metadata")
    if isinstance(meta, dict):
        candidates.extend([
            meta.get("rating"),
            meta.get("float_rate"),
            meta.get("text_rate"),
        ])

    for raw in candidates:
        if raw in (None, ""):
            continue
        try:
            val = float(raw)
        except Exception:
            try:
                val = float(str(raw).replace(",", "").strip())
            except Exception:
                continue

        if val > 5.0:
            val = val / 2.0

        return max(0.0, min(5.0, val))

    return 4.0


def _get_review_stats(
    bakery: Dict[str, Any],
    review_stats_cache: Dict[str, Tuple[int, Dict[str, int]]],
) -> Tuple[int, Dict[str, int]]:
    """
    review_stats_cache 에서 (총 리뷰/언급 수, 키워드별 카운트)를 가져온다.
    """
    name = bakery.get("name") or bakery.get("slug_en") or ""
    total, kw_counts = review_stats_cache.get(name, (0, {}))
    return int(total), (kw_counts or {})


def _get_keywords(
    bakery: Dict[str, Any]
) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    """
    현재 스냅샷 구조에 맞춰 최종 키워드와 keyword_stats를 가져온다.

    우선순위:
    1) bakery["keyword_details"]["final_keywords"]
    2) bakery["final_keywords"]
    3) bakery["keywords"]

    keyword_stats:
    - bakery["keyword_details"]["keyword_stats"]
    """
    kd = bakery.get("keyword_details") or {}
    if not isinstance(kd, dict):
        kd = {}

    kw_stats = kd.get("keyword_stats") or {}
    if not isinstance(kw_stats, dict):
        kw_stats = {}

    final_keywords: List[str] = []

    candidates = [
        kd.get("final_keywords"),
        bakery.get("final_keywords"),
        bakery.get("keywords"),
    ]

    for candidate in candidates:
        if isinstance(candidate, list):
            for item in candidate:
                token = str(item or "").strip().strip('"')
                if token and token not in final_keywords:
                    final_keywords.append(token)

    return final_keywords, kw_stats


def _extract_menu_match_stats(
    bakery: Dict[str, Any],
    menu_keywords: List[str],
    review_stats_cache: Dict[str, Tuple[int, Dict[str, int]]],
) -> Tuple[int, float, int]:
    """
    특정 메뉴 키워드에 대해
    - menu_count: 언급 절대량(pos_count 기반, 없으면 캐시 fallback)
    - menu_ratio: 전체 키워드 대비 비율
    - menu_match_cnt: final_keywords/keywords 매칭 개수
    """
    if not menu_keywords:
        return 0, 0.0, 0

    final_keywords, kw_stats = _get_keywords(bakery)
    final_kw_set = set(final_keywords)

    total_reviews, review_kw_counts = _get_review_stats(bakery, review_stats_cache)

    if total_reviews <= 0:
        total_reviews = sum(_safe_int(v.get("pos_count"), 0) for v in kw_stats.values())

    menu_count = 0
    menu_ratio_values: List[float] = []
    menu_match_cnt = 0

    for mk in menu_keywords:
        if mk in final_kw_set:
            menu_match_cnt += 1

        stat = kw_stats.get(mk) or {}
        pos_count = _safe_int(stat.get("pos_count"), 0)
        ratio = _safe_float(stat.get("ratio"), -1.0)

        if pos_count <= 0:
            pos_count = _safe_int(review_kw_counts.get(mk), 0)

        menu_count += pos_count

        if ratio >= 0:
            menu_ratio_values.append(ratio)
        else:
            denom = max(total_reviews, 1)
            menu_ratio_values.append(pos_count / denom)

    menu_ratio = sum(menu_ratio_values) / len(menu_ratio_values) if menu_ratio_values else 0.0
    menu_ratio = _clamp(menu_ratio, 0.0, 1.0)

    return menu_count, menu_ratio, menu_match_cnt


def _coerce_waiting_value_to_minutes(raw: Any) -> Optional[int]:
    if raw in (None, "", "-", "N/A", "없음", "없어요"):
        return None

    if isinstance(raw, (int, float)):
        val = int(raw)
        return val if val >= 0 else None

    text = str(raw).strip()
    if not text:
        return None

    if text in ["바로입장", "대기없음", "웨이팅없음", "즉시입장"]:
        return 0

    import re

    m = re.search(r"(\d+)\s*(분|min)", text, re.IGNORECASE)
    if m:
        return int(m.group(1))

    h = re.search(r"(\d+)\s*시간", text)
    mm = re.search(r"(\d+)\s*분", text)
    if h:
        hour = int(h.group(1))
        minute = int(mm.group(1)) if mm else 0
        return hour * 60 + minute

    if text.isdigit():
        return int(text)

    return None


def _parse_waiting_time_minutes(bakery: Dict[str, Any]) -> Optional[int]:
    candidate_keys = [
        "waiting_time",
        "waitingTime",
        "avg_waiting_time",
        "avgWaitingTime",
        "avg_waiting_minutes",
        "waiting_minutes",
        "wait_time",
        "waitTime",
        "waiting",
    ]

    for key in candidate_keys:
        raw = bakery.get(key)
        minutes = _coerce_waiting_value_to_minutes(raw)
        if minutes is not None:
            return minutes

    for parent_key in ["stats", "metadata"]:
        obj = bakery.get(parent_key)
        if isinstance(obj, dict):
            for sub_key in candidate_keys:
                minutes = _coerce_waiting_value_to_minutes(obj.get(sub_key))
                if minutes is not None:
                    return minutes

    return None


def _minutes_to_hhmm(minutes: Optional[int]) -> Optional[str]:
    if minutes is None:
        return None
    hh = minutes // 60
    mm = minutes % 60
    return f"{hh:02d}:{mm:02d}"


def _coerce_time_to_minutes(raw: Any) -> Optional[int]:
    if raw in (None, "", "-", "N/A"):
        return None

    import re

    text = str(raw).strip()
    m = re.search(r"(\d{1,2})\s*:\s*(\d{2})", text)
    if not m:
        return None

    hh = int(m.group(1))
    mm = int(m.group(2))
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return hh * 60 + mm
    return None


def _extract_first_open_time_from_text(raw: Any) -> Optional[int]:
    if raw in (None, "", "-", "N/A"):
        return None

    import re

    text = str(raw)
    matches = re.findall(r"(\d{1,2})\s*:\s*(\d{2})", text)
    if not matches:
        return None

    hh = int(matches[0][0])
    mm = int(matches[0][1])

    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return hh * 60 + mm
    return None


def _parse_opening_time_minutes(bakery: Dict[str, Any]) -> Optional[int]:
    explicit_keys = ["open_time", "opening_time", "openTime", "openingTime"]

    for key in explicit_keys:
        minutes = _coerce_time_to_minutes(bakery.get(key))
        if minutes is not None:
            return minutes

    text_candidates = [
        bakery.get("businessHours"),
        bakery.get("business_hours"),
        bakery.get("business_hours_raw"),
        bakery.get("today_business_hours"),
        bakery.get("opening_hours"),
    ]

    for raw in text_candidates:
        minutes = _extract_first_open_time_from_text(raw)
        if minutes is not None:
            return minutes

    return None


def _compute_arrival_buffer_minutes(waiting_minutes: Optional[int]) -> int:
    if waiting_minutes is None or waiting_minutes <= 0:
        return 0
    return min(40, max(10, waiting_minutes // 2))


def _recommended_arrival_time(
    opening_minutes: Optional[int],
    waiting_minutes: Optional[int],
) -> Optional[int]:
    if opening_minutes is None:
        return None

    buffer_min = _compute_arrival_buffer_minutes(waiting_minutes)
    arrival = max(0, opening_minutes - buffer_min)
    return arrival