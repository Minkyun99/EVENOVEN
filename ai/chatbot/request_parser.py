from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from schemas import DateTimeConstraint, LocationFilter, TransportMode
from location_module import extract_location_from_query, detect_transport_mode
from time_module import parse_date_time_from_query, get_trip_days
from ranking_module import extract_menu_keywords

from region_config import (
    get_city_of_district,
    resolve_admin_area,
)


@dataclass
class ResolvedRequestContext:
    original_message: str
    effective_query: str
    keyword_dict: Dict[str, Any]
    loc_filter: Optional[LocationFilter]
    transport_mode: TransportMode
    dt_constraint: DateTimeConstraint
    menu_keywords: List[str]
    query_type: str
    intent_flags: Dict[str, Any]
    search_queries: List[str]
    logs: List[str] = field(default_factory=list)


def normalize_transport_from_keyword(value: Optional[str]) -> Optional[TransportMode]:
    if not value:
        return None

    raw = str(value).strip()
    if not raw:
        return None

    lowered = raw.replace(" ", "").lower()

    mapping = {
        "도보": TransportMode.WALK,
        "걸어서": TransportMode.WALK,
        "걷기": TransportMode.WALK,
        "walk": TransportMode.WALK,

        "지하철": TransportMode.SUBWAY,
        "전철": TransportMode.SUBWAY,
        "subway": TransportMode.SUBWAY,
        "metro": TransportMode.SUBWAY,

        "버스": TransportMode.BUS,
        "bus": TransportMode.BUS,

        "대중교통": TransportMode.TRANSIT_MIXED,
        "대중교통으로": TransportMode.TRANSIT_MIXED,
        "public": TransportMode.TRANSIT_MIXED,
        "publictransport": TransportMode.TRANSIT_MIXED,
        "transit": TransportMode.TRANSIT_MIXED,

        "자차": TransportMode.CAR,
        "자동차": TransportMode.CAR,
        "차": TransportMode.CAR,
        "운전": TransportMode.CAR,
        "car": TransportMode.CAR,
        "drive": TransportMode.CAR,
    }
    return mapping.get(lowered)


def transport_mode_to_korean(mode: TransportMode) -> str:
    if mode == TransportMode.WALK:
        return "도보"
    if mode == TransportMode.SUBWAY:
        return "지하철"
    if mode == TransportMode.BUS:
        return "버스"
    if mode == TransportMode.CAR:
        return "자차"
    return "대중교통"


def transport_log_text(mode: TransportMode) -> str:
    if mode == TransportMode.WALK:
        return "🚶 이동 수단 인식: 도보 기준 동선 최적화"
    if mode == TransportMode.SUBWAY:
        return "🚇 이동 수단 인식: 지하철 기준 동선 최적화"
    if mode == TransportMode.BUS:
        return "🚌 이동 수단 인식: 버스 기준 동선 최적화"
    if mode == TransportMode.CAR:
        return "🚗 이동 수단 인식: 자차 기준 동선 최적화"
    return "🚉🚌 이동 수단 인식: 지하철+버스 혼합(대중교통) 기준 동선 최적화"


def has_real_location(loc: Optional[LocationFilter]) -> bool:
    if loc is None:
        return False
    kind = getattr(loc, "kind", None)
    return kind is not None and kind != "none"


def has_meaningful_datetime(dt: Optional[DateTimeConstraint]) -> bool:
    if dt is None:
        return False
    return bool(
        getattr(dt, "has_date_range", False)
        or getattr(dt, "start_date", None) is not None
        or getattr(dt, "end_date", None) is not None
        or getattr(dt, "start_time", None) is not None
        or getattr(dt, "end_time", None) is not None
        or getattr(dt, "use_now_if_missing", False)
    )


def build_empty_datetime_constraint() -> DateTimeConstraint:
    dt = DateTimeConstraint(
        has_date_range=False,
        start_date=None,
        end_date=None,
        start_time=None,
        end_time=None,
        use_now_if_missing=False,
    )
    for key, value in {
        "is_today_request": False,
        "is_immediate_request": False,
        "trip_days": 1,
    }.items():
        try:
            setattr(dt, key, value)
        except Exception:
            pass
    return dt


def _parse_ymd(v: Optional[str]) -> Optional[date]:
    if not v:
        return None
    try:
        return datetime.strptime(str(v).strip(), "%Y-%m-%d").date()
    except Exception:
        return None


def build_datetime_constraint_from_keyword(keyword_dict: Dict[str, Any]) -> Optional[DateTimeConstraint]:
    start_raw = keyword_dict.get("startDate")
    end_raw = keyword_dict.get("endDate")

    if not start_raw and not end_raw:
        return None

    start_date = _parse_ymd(start_raw)
    end_date = _parse_ymd(end_raw) or start_date

    if start_date is None and end_date is None:
        return None
    if start_date is None:
        start_date = end_date
    if end_date is None:
        end_date = start_date

    today = datetime.now().date()
    is_today_request = bool(start_date == today and end_date == today)

    dt = DateTimeConstraint(
        has_date_range=True,
        start_date=start_date,
        end_date=end_date,
        start_time=None,
        end_time=None,
        use_now_if_missing=is_today_request,
    )

    for key, value in {
        "is_today_request": is_today_request,
        "is_immediate_request": False,
        "trip_days": max(1, min(3, (end_date - start_date).days + 1)),
    }.items():
        try:
            setattr(dt, key, value)
        except Exception:
            pass

    return dt


def format_location_text(loc_filter: Optional[LocationFilter]) -> str:
    if not has_real_location(loc_filter):
        return "없음"

    kind = getattr(loc_filter, "kind", None)
    if kind == "district":
        city = getattr(loc_filter, "city", None)
        district = getattr(loc_filter, "district", None)
        return " ".join([x for x in [city, district] if x]).strip()

    if kind == "city":
        return str(getattr(loc_filter, "city", "")).strip()

    if kind == "point":
        label = getattr(loc_filter, "label", None)
        if label:
            return str(label)
        city = getattr(loc_filter, "city", None)
        district = getattr(loc_filter, "district", None)
        if city and district:
            return f"{city} {district}"
        if city:
            return str(city)
        if district:
            return str(district)
        return "장소 주변"

    return "없음"


def coerce_keyword_dict(keyword: Optional[Any]) -> Dict[str, Any]:
    if keyword is None:
        return {
            "region": None,
            "city": None,
            "district": None,
            "startDate": None,
            "endDate": None,
            "keywords": [],
            "transport": None,
            "raw_text": None,
        }

    if isinstance(keyword, dict):
        src = keyword
    else:
        src = {
            "region": getattr(keyword, "region", None),
            "city": getattr(keyword, "city", None),
            "district": getattr(keyword, "district", None),
            "startDate": getattr(keyword, "startDate", None),
            "endDate": getattr(keyword, "endDate", None),
            "keywords": getattr(keyword, "keywords", None),
            "transport": getattr(keyword, "transport", None),
            "raw_text": getattr(keyword, "raw_text", None),
        }

    def _clean(v: Any) -> Optional[str]:
        if v is None:
            return None
        s = str(v).strip()
        return s or None

    keywords = src.get("keywords") or []
    if not isinstance(keywords, list):
        keywords = []

    region = _clean(src.get("region"))
    city = _clean(src.get("city"))
    district = _clean(src.get("district"))

    norm_region, norm_city, norm_district = resolve_admin_area(
        region=region,
        city=city or region,
        district=district,
    )

    return {
        "region": norm_region,
        "city": norm_city,
        "district": norm_district,
        "startDate": _clean(src.get("startDate")),
        "endDate": _clean(src.get("endDate")),
        "keywords": [str(x).strip() for x in keywords if str(x).strip()],
        "transport": _clean(src.get("transport")),
        "raw_text": _clean(src.get("raw_text")),
    }


def parse_location_from_message(message: str) -> Tuple[Optional[LocationFilter], List[str]]:
    """
    위치는 오직 message만 기준으로 파싱한다.
    keyword의 region/district/city를 섞어서 재시도하지 않는다.

    규칙:
    1) message에 위치가 있으면 그 결과만 사용
    2) message에 위치가 없으면 None 반환
    3) keyword fallback은 resolve_location()에서만 처리
    """
    logs: List[str] = []
    text = (message or "").strip()

    if not text:
        logs.append("ℹ️ message 위치 파싱 스킵: 빈 메시지")
        return None, logs

    try:
        loc_filter, loc_logs = extract_location_from_query(text)
        logs.extend(loc_logs)

        if has_real_location(loc_filter):
            kind = getattr(loc_filter, "kind", None)
            if kind in ("district", "city"):
                logs.append(f"📍 message 행정구역 파싱: {format_location_text(loc_filter)}")
            elif kind == "point":
                logs.append(f"📍 message 기준 위치 파싱: {format_location_text(loc_filter)}")
            logs.append("✅ 위치 소스: message only")
            return loc_filter, logs

        logs.append("ℹ️ message에서 위치를 찾지 못함")
        return None, logs

    except Exception as e:
        logs.append(f"⚠️ message 위치 파싱 실패: {e}")
        return None, logs


_EXPLICIT_TRANSPORT_TOKENS = [
    "도보", "걸어서", "걷기",
    "지하철", "전철",
    "버스", "대중교통",
    "자차", "자동차", "운전", "차로",
]


def _message_has_explicit_transport(message: str) -> bool:
    compact = (message or "").replace(" ", "")
    return any(token in compact for token in _EXPLICIT_TRANSPORT_TOKENS)


def parse_transport_from_message(message: str) -> Tuple[Optional[TransportMode], List[str]]:
    logs: List[str] = []
    text = (message or "").strip()

    if not text:
        logs.append("ℹ️ message 이동수단 파싱 스킵: 빈 메시지")
        return None, logs

    if not _message_has_explicit_transport(text):
        logs.append("ℹ️ message에서 이동수단을 찾지 못함")
        return None, logs

    try:
        mode, detect_logs = detect_transport_mode(text)
        logs.extend(detect_logs)

        if mode is not None:
            return mode, logs

        logs.append("ℹ️ message에서 이동수단을 찾지 못함")
        return None, logs

    except Exception as e:
        logs.append(f"⚠️ message 이동수단 파싱 실패: {e}")
        return None, logs


def parse_datetime_from_message(message: str) -> Tuple[Optional[DateTimeConstraint], List[str]]:
    logs: List[str] = []
    text = (message or "").strip()

    if not text:
        logs.append("ℹ️ message 날짜 파싱 스킵: 빈 메시지")
        return None, logs

    try:
        dt = parse_date_time_from_query(text)
        if has_meaningful_datetime(dt):
            logs.append(
                "🕒 시간/날짜 파싱 결과: "
                f"has_date_range={getattr(dt, 'has_date_range', None)}, "
                f"start_date={getattr(dt, 'start_date', None)}, "
                f"end_date={getattr(dt, 'end_date', None)}, "
                f"start_time={getattr(dt, 'start_time', None)}, "
                f"end_time={getattr(dt, 'end_time', None)}, "
                f"use_now_if_missing={getattr(dt, 'use_now_if_missing', None)}, "
                f"is_today_request={getattr(dt, 'is_today_request', None)}, "
                f"is_immediate_request={getattr(dt, 'is_immediate_request', None)}, "
                f"trip_days={getattr(dt, 'trip_days', None)}"
            )
            return dt, logs

        logs.append("ℹ️ message에서 날짜/시간 조건을 찾지 못함")
        return None, logs

    except Exception as e:
        logs.append(f"⚠️ message 날짜 파싱 실패: {e}")
        return None, logs


def parse_menu_keywords_from_message(message: str, menu_keywords_set: set) -> Tuple[List[str], List[str]]:
    logs: List[str] = []
    text = (message or "").strip()

    if not text:
        logs.append("ℹ️ message 메뉴 키워드 파싱 스킵: 빈 메시지")
        return [], logs

    try:
        menu_keywords = extract_menu_keywords(text, menu_keywords_set) or []
        menu_keywords = [str(x).strip() for x in menu_keywords if str(x).strip()]

        if menu_keywords:
            logs.append(f"🍞 메뉴 키워드 인식: {menu_keywords}")
            return menu_keywords, logs

        logs.append("ℹ️ message에서 메뉴 키워드를 찾지 못함")
        return [], logs

    except Exception as e:
        logs.append(f"⚠️ message 메뉴 키워드 파싱 실패: {e}")
        return [], logs


def resolve_location(
    parsed_location: Optional[LocationFilter],
    keyword_dict: Dict[str, Any],
) -> Tuple[Optional[LocationFilter], List[str]]:
    logs: List[str] = []

    if has_real_location(parsed_location):
        logs.append("✅ 위치 결정: message 파싱 결과만 사용")
        return parsed_location, logs

    region = keyword_dict.get("region")
    city = keyword_dict.get("city")
    district = keyword_dict.get("district")

    region, city, district = resolve_admin_area(
        region=region,
        city=city,
        district=district,
    )

    if city and district:
        loc = LocationFilter(
            kind="district",
            city=city,
            district=district,
            lat=None,
            lon=None,
            radius_km=None,
        )
        logs.append(f"📍 위치 결정: keyword fallback 사용 ({city} {district})")
        return loc, logs

    if city:
        loc = LocationFilter(
            kind="city",
            city=city,
            district=None,
            lat=None,
            lon=None,
            radius_km=None,
        )
        logs.append(f"📍 위치 결정: keyword fallback 사용 ({city})")
        return loc, logs

    if district:
        inferred_city = get_city_of_district(district)
        loc = LocationFilter(
            kind="district",
            city=inferred_city,
            district=district,
            lat=None,
            lon=None,
            radius_km=None,
        )
        if inferred_city:
            logs.append(f"📍 위치 결정: keyword fallback 사용 ({inferred_city} {district})")
        else:
            logs.append(f"📍 위치 결정: keyword fallback 사용 ({district})")
        return loc, logs

    if region:
        logs.append(f"ℹ️ keyword region만 존재: {region} (district 없음)")
        return None, logs

    logs.append("ℹ️ 최종 위치 없음")
    return None, logs


def resolve_transport(parsed_transport: Optional[TransportMode], keyword_dict: Dict[str, Any]) -> Tuple[TransportMode, List[str]]:
    logs: List[str] = []

    if parsed_transport is not None:
        logs.append("✅ 이동수단 결정: message 파싱 결과 우선 사용")
        return parsed_transport, logs

    kw_mode = normalize_transport_from_keyword(keyword_dict.get("transport"))
    if kw_mode is not None:
        logs.append(f"🚉 keyword 이동수단 보강: {keyword_dict.get('transport')}")
        logs.append(transport_log_text(kw_mode))
        return kw_mode, logs

    default_mode = TransportMode.TRANSIT_MIXED
    logs.append("🚉 keyword 이동수단 없음: 기본값 대중교통 사용")
    logs.append(transport_log_text(default_mode))
    return default_mode, logs


def resolve_datetime(parsed_datetime: Optional[DateTimeConstraint], keyword_dict: Dict[str, Any]) -> Tuple[DateTimeConstraint, List[str]]:
    logs: List[str] = []

    if has_meaningful_datetime(parsed_datetime):
        logs.append("✅ 날짜시간 결정: message 파싱 결과 우선 사용")
        return parsed_datetime, logs

    kw_dt = build_datetime_constraint_from_keyword(keyword_dict)
    if kw_dt is not None:
        logs.append("🗓 keyword 날짜 보강 성공")
        logs.append(
            "🕒 시간/날짜 파싱 결과: "
            f"has_date_range={getattr(kw_dt, 'has_date_range', None)}, "
            f"start_date={getattr(kw_dt, 'start_date', None)}, "
            f"end_date={getattr(kw_dt, 'end_date', None)}, "
            f"start_time={getattr(kw_dt, 'start_time', None)}, "
            f"end_time={getattr(kw_dt, 'end_time', None)}, "
            f"use_now_if_missing={getattr(kw_dt, 'use_now_if_missing', None)}, "
            f"is_today_request={getattr(kw_dt, 'is_today_request', None)}, "
            f"is_immediate_request={getattr(kw_dt, 'is_immediate_request', None)}, "
            f"trip_days={getattr(kw_dt, 'trip_days', None)}"
        )
        return kw_dt, logs

    empty_dt = build_empty_datetime_constraint()
    logs.append("ℹ️ 날짜시간 조건 없음")
    return empty_dt, logs


def build_effective_query(
    message: str,
    loc_filter: Optional[LocationFilter],
    transport_mode: TransportMode,
    dt_constraint: DateTimeConstraint,
    menu_keywords: List[str],
    keyword_dict: Dict[str, Any],
) -> str:
    parts: List[str] = []

    loc_text = format_location_text(loc_filter)
    if loc_text != "없음":
        parts.append(loc_text)

    if menu_keywords:
        parts.append(" ".join(menu_keywords))

    parts.append((message or "").strip())

    if getattr(dt_constraint, "start_date", None) is not None:
        if getattr(dt_constraint, "end_date", None) is not None:
            if dt_constraint.start_date == dt_constraint.end_date:
                parts.append(f"{dt_constraint.start_date.isoformat()}에 갈 예정이야")
            else:
                parts.append(
                    f"{dt_constraint.start_date.isoformat()}부터 {dt_constraint.end_date.isoformat()}까지 갈 예정이야"
                )

    parts.append(f"{transport_mode_to_korean(transport_mode)}으로 이동할게")

    return " ".join([p for p in parts if p]).strip()


def detect_query_type(message: str) -> str:
    compact = (message or "").replace(" ", "")
    knowledge_tokens = [
        "무슨뜻", "뜻", "설명", "차이", "비교", "유래",
        "역사", "정의", "종류", "어떻게만들", "제법", "레시피",
        "왜", "무엇",
    ]
    if any(token in compact for token in knowledge_tokens):
        return "knowledge"
    return "recommendation"


def build_intent_flags(menu_keywords: List[str], effective_query: str) -> Dict[str, Any]:
    compact = (effective_query or "").replace(" ", "")
    return {
        "is_flagship_tour": any(token in compact for token in ["대표", "시그니처", "유명한", "필수", "투어"]),
        "has_menu_focus": len(menu_keywords) > 0,
    }


def build_search_queries(
    effective_query: str,
    loc_filter: Optional[LocationFilter],
    menu_keywords: List[str],
) -> List[str]:
    queries: List[str] = []

    def add(q: str):
        q = " ".join((q or "").split()).strip()
        if q and q not in queries:
            queries.append(q)

    add(effective_query)

    loc_text = format_location_text(loc_filter)
    loc_core = loc_text if loc_text != "없음" else ""

    if loc_core:
        add(f"{loc_core} 디저트 빵집 베이커리")

    if loc_core and menu_keywords:
        add(f"{loc_core} {' '.join(menu_keywords)} 맛집 베이커리")

    if menu_keywords:
        add(f"{' '.join(menu_keywords)} 잘하는 빵집")

    return queries


def resolve_request_context(
    message: str,
    keyword: Optional[Any],
    menu_keywords_set: set,
) -> ResolvedRequestContext:
    logs: List[str] = []

    original_message = (message or "").strip()
    keyword_dict = coerce_keyword_dict(keyword)

    parsed_location, loc_logs = parse_location_from_message(original_message)
    logs.extend(loc_logs)

    parsed_transport, transport_logs = parse_transport_from_message(original_message)
    logs.extend(transport_logs)

    parsed_datetime, dt_logs = parse_datetime_from_message(original_message)
    logs.extend(dt_logs)

    parsed_menu_keywords, menu_logs = parse_menu_keywords_from_message(original_message, menu_keywords_set)
    logs.extend(menu_logs)

    loc_filter, loc_fallback_logs = resolve_location(parsed_location, keyword_dict)
    logs.extend(loc_fallback_logs)

    transport_mode, transport_fallback_logs = resolve_transport(parsed_transport, keyword_dict)
    logs.extend(transport_fallback_logs)

    dt_constraint, dt_fallback_logs = resolve_datetime(parsed_datetime, keyword_dict)
    logs.extend(dt_fallback_logs)

    final_menu_keywords = parsed_menu_keywords or keyword_dict.get("keywords") or []

    effective_query = build_effective_query(
        message=original_message,
        loc_filter=loc_filter,
        transport_mode=transport_mode,
        dt_constraint=dt_constraint,
        menu_keywords=final_menu_keywords,
        keyword_dict=keyword_dict,
    )

    query_type = detect_query_type(original_message)
    intent_flags = build_intent_flags(final_menu_keywords, effective_query)
    search_queries = build_search_queries(effective_query, loc_filter, final_menu_keywords)

    logs.append(f"🧩 effective_query: {effective_query}")
    logs.append(f"🧩 keyword_dict: {keyword_dict}")
    logs.append(f"🧩 trip_days: {get_trip_days(dt_constraint)}")
    logs.append(f"🧩 search_queries: {search_queries}")

    return ResolvedRequestContext(
        original_message=original_message,
        effective_query=effective_query,
        keyword_dict=keyword_dict,
        loc_filter=loc_filter,
        transport_mode=transport_mode,
        dt_constraint=dt_constraint,
        menu_keywords=final_menu_keywords,
        query_type=query_type,
        intent_flags=intent_flags,
        search_queries=search_queries,
        logs=logs,
    )