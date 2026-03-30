from __future__ import annotations

import inspect
import json
import logging
import os
import re
import requests as _requests
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence

from schemas import DateTimeConstraint, LocationFilter, TransportMode
from location_module import extract_location_from_query
from region_config import (
    CITY_DISTRICT_MAP,
    DISTRICT_TO_CITY_MAP,
    infer_city_from_district,
    normalize_city,
    normalize_district,
)

# =========================================================
# Gemini 기반 message 파싱
# =========================================================
_GEMINI_URL = (
    "https://gms.ssafy.io/gmsapi/generativelanguage.googleapis.com"
    "/v1beta/models/gemini-2.0-flash-lite:generateContent"
)

_GEMINI_PARSE_PROMPT = """\
아래 사용자 메시지에서 빵집 추천에 필요한 정보를 추출하여 JSON으로만 응답하세요.
다른 설명 없이 JSON만 출력하세요.

추출 규칙:
- location_query: 위치/장소 표현을 도시명을 포함하여 추출.
  예) "부산시 서면 근처" → "부산 서면", "대전역 근처" → "대전역", "서울시 강남구" → "서울 강남구"
  "근처/주변/인근" 같은 수식어는 제외. 도시가 명시됐으면 반드시 포함. 없으면 null
- transport: 이동수단 (walk/subway/bus/car/transit_mixed) — 언급 없으면 null
- date_hint: 날짜 표현 (예: "오늘", "내일", "3월 30일") — 없으면 null
- keywords: 빵/메뉴/식감/맛/토핑/분위기 관련 키워드 배열.
  아래 목록에서만 선택(목록에 없으면 제외):
  메뉴: 개성주악,까눌레,꽈배기,도넛,롤케이크,마들렌,마카롱,맘모스빵,머핀,몽블랑,바게트,버터떡,베이글,브라우니,뺑오쇼콜라,산도,상하이 버터떡,샌드베이글,샌드위치,서울버터떡,소금빵,수플레,슈,스콘,식빵,앙버터,에그타르트,쫀득빵,쫀득쿠키,초코바게트,치아바타,케이크,쿠키,크로와상,크루키,크룽지,타르트,파운드,파이,페스츄리,푸딩,프레첼,프렌치토스트,휘낭시에,두쫀쿠
  식감: 겉바속쫀,겉바속촉,결이 살아있는,구운,꾸덕,꾸덕한,눅진,말랑,바삭,바삭한,부드러운,부들부들,쫀득,쫀득한,쫄깃,쫄깃한,촉촉한,파사삭,폭신한,흐물한
  맛: 건강한,고소꼬소,고소한,꿀조합,단짠,달달한,달콤한,담백한,매콤한,상큼한,새콤달콤한,새콤한,씁쓸한,은은한,진득한,진한,향긋한,짭짤한
  토핑: 감자,고구마,귤,그릭 요거트,단호박,딸기,땅콩,레몬,마늘,마시멜로우,말차,말차초코,말차크림,망고,메밀,메이플,모찌,무화과,바나나,바닐라,바질,밤,블루베리,사과,샤인머스캣,소시지,쏠티카라멜,앙버터,얼그레이,오렌지,올리브,우유 크림,우유크림,자몽,체리,초코,초코크림,초콜릿,치즈,카다이프,커스터드,코코아 번,크림,크림치즈,티코,팥,포도,피스타치오,피스타치오 크림,피스타치오 페이스트,피칸,헤이즐넛
  편의/분위기: SNS 감성,SNS 화제,가성비 좋아요,감성,넓은 좌석 공간,분위기 좋아요,사진 예뻐요,애견동반,웨이팅,인기,인스타그래머블,재방문 의사,주차 가능,쾌적한 공간,트렌드,핫플레이스
  없으면 []

사용자 메시지: "{message}"

JSON 출력:"""


def _call_gemini_parse(message: str) -> Optional[Dict[str, Any]]:
    gms_key = os.getenv("GMS_KEY", "").strip()
    if not gms_key:
        return None
    prompt = _GEMINI_PARSE_PROMPT.format(message=message.replace('"', "'"))
    try:
        resp = _requests.post(
            _GEMINI_URL,
            headers={"Content-Type": "application/json", "x-goog-api-key": gms_key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.0, "maxOutputTokens": 256},
            },
            timeout=5,
        )
        resp.raise_for_status()
        data = resp.json()
        raw_text = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
            .strip()
        )
        raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
        raw_text = re.sub(r"\s*```$", "", raw_text)
        parsed = json.loads(raw_text)
        if isinstance(parsed, dict):
            logger.info("[GeminiParse] 결과: %s", parsed)
            return parsed
    except Exception as e:
        logger.warning("[GeminiParse] 실패: %s", e)
    return None


def _apply_gemini_result(
    gemini: Dict[str, Any],
    message: str,
    menu_keywords_set: Iterable[str],
    alias_reverse_map: Optional[Dict[str, str]] = None,
) -> tuple[Optional[LocationFilter], Optional[Any], Optional[DateTimeConstraint], List[str], List[str]]:
    logs: List[str] = []
    alias_map = alias_reverse_map or {}

    # 위치
    loc_filter: Optional[LocationFilter] = None
    location_query = (gemini.get("location_query") or "").strip()
    if location_query:
        logs.append(f"🤖 Gemini 위치 추출: '{location_query}'")
        try:
            lf, lf_logs = extract_location_from_query(location_query)
            logs.extend(lf_logs)
            kind = getattr(lf, "kind", "none") or "none"
            if kind != "none":
                loc_filter = lf
                logs.append(f"✅ Gemini 위치 파싱 성공: {loc_filter}")
            else:
                logs.append("⚠️ Gemini 위치 파싱 결과 없음 (kind=none)")
        except Exception as e:
            logs.append(f"⚠️ Gemini 위치 파싱 실패: {e}")

    # 이동수단
    transport_mode = None
    transport_raw = (gemini.get("transport") or "").strip().lower()
    if transport_raw:
        transport_mode = _resolve_transport_mode(transport_raw)
        logs.append(f"🤖 Gemini 이동수단: {transport_raw}")

    # 날짜
    dt_constraint: Optional[DateTimeConstraint] = None
    date_hint = (gemini.get("date_hint") or "").strip()
    if date_hint:
        dt_constraint, dt_logs = _parse_datetime_from_message(date_hint)
        if dt_constraint is None:
            dt_constraint, dt_logs = _parse_datetime_from_message(message)
        logs.extend(dt_logs)
        if dt_constraint:
            logs.append(f"🤖 Gemini 날짜 힌트: '{date_hint}'")

    # 키워드 — alias 정규화 포함
    menu_keywords: List[str] = []
    raw_kws = gemini.get("keywords") or []
    if isinstance(raw_kws, list):
        all_kw_set = {str(x).strip() for x in menu_keywords_set if str(x).strip()}
        for kw in raw_kws:
            kw = str(kw).strip()
            if not kw:
                continue
            kw = alias_map.get(kw, kw)  # alias → canonical
            if kw in all_kw_set:
                menu_keywords.append(kw)
            else:
                for candidate in sorted(all_kw_set, key=len, reverse=True):
                    if candidate in kw or kw in candidate:
                        if candidate not in menu_keywords:
                            menu_keywords.append(candidate)
                        break
        if menu_keywords:
            logs.append(f"🤖 Gemini 키워드: {menu_keywords}")

    return loc_filter, transport_mode, dt_constraint, menu_keywords, logs


def _message_has_location_hint(message: str) -> bool:
    text = (message or "").strip()
    if not text:
        return False
    for aliases in CITY_ALIASES.values():
        if any(a in text for a in aliases):
            return True
    if re.search(r"[가-힣]+(?:구|군)", text):
        return True
    if re.search(r"[가-힣0-9A-Za-z]+역", text):
        return True
    if re.search(r"[가-힣0-9A-Za-z].{1,20}?(?:근처|주변|인근|부근)", text):
        return True
    return False


# =========================================================
# Public result model
# =========================================================

@dataclass
class ResolvedRequestContext:
    original_message: str
    keyword_dict: Dict[str, Any]
    effective_query: str
    loc_filter: Optional[LocationFilter]
    dt_constraint: DateTimeConstraint
    transport_mode: Any
    menu_keywords: List[str]
    search_queries: List[str]
    query_type: str
    intent_flags: Dict[str, Any] = field(default_factory=dict)
    logs: List[str] = field(default_factory=list)


# =========================================================
# Constants
# =========================================================

SEOUL_DISTRICTS = {
    "강남구", "강동구", "강북구", "강서구", "관악구", "광진구", "구로구", "금천구",
    "노원구", "도봉구", "동대문구", "동작구", "마포구", "서대문구", "서초구",
    "성동구", "성북구", "송파구", "양천구", "영등포구", "용산구", "은평구",
    "종로구", "중구", "중랑구",
}

CITY_ALIASES = {
    "서울": "서울", "서울시": "서울", "서울특별시": "서울",
    "부산": "부산", "부산시": "부산", "부산광역시": "부산",
    "대구": "대구", "대구시": "대구", "대구광역시": "대구",
    "인천": "인천", "인천시": "인천", "인천광역시": "인천",
    "광주": "광주", "광주시": "광주", "광주광역시": "광주",
    "대전": "대전", "대전시": "대전", "대전광역시": "대전",
    "울산": "울산", "울산시": "울산", "울산광역시": "울산",
    "세종": "세종", "세종시": "세종", "세종특별자치시": "세종",
    "경기": "경기", "경기도": "경기",
    "강원": "강원", "강원도": "강원",
    "충북": "충북", "충청북도": "충북",
    "충남": "충남", "충청남도": "충남",
    "전북": "전북", "전라북도": "전북",
    "전남": "전남", "전라남도": "전남",
    "경북": "경북", "경상북도": "경북",
    "경남": "경남", "경상남도": "경남",
    "제주": "제주", "제주도": "제주", "제주특별자치도": "제주",
}

KNOWLEDGE_HINTS = (
    "뭐야", "무엇", "설명", "뜻", "유래", "차이", "종류", "레시피", "만드는 법",
    "칼로리", "보관", "역사", "정의", "알려줘",
)
RECOMMENDATION_HINTS = (
    "추천", "맛집", "빵집", "베이커리", "카페", "디저트", "코스", "루트", "일정"
)

CAR_TOKENS = ("자차", "차로", "자동차", "운전", "주차", "렌트", "렌터카", "car")
WALK_TOKENS = ("도보", "걸어", "걸어서", "산책", "walk")
BUS_TOKENS = ("버스",)
SUBWAY_TOKENS = ("지하철", "전철", "subway")
TRANSIT_TOKENS = ("대중교통", "환승", "버스+지하철", "버스 지하철", "transit", "transit_mixed")

NOW_WORDS = ("지금", "당장", "바로")
TODAY_WORDS = ("오늘",)
TOMORROW_WORDS = ("내일",)
DAY_AFTER_TOMORROW_WORDS = ("모레",)

TIME_RANGE_PATTERNS = [
    re.compile(r"(?P<sh>\d{1,2})\s*시\s*(?:부터|~|-)\s*(?P<eh>\d{1,2})\s*시"),
    re.compile(r"(?P<sh>\d{1,2})\s*:\s*(?P<sm>\d{2})\s*(?:부터|~|-)\s*(?P<eh>\d{1,2})\s*:\s*(?P<em>\d{2})"),
]

DATE_RANGE_PATTERN = re.compile(
    r"(?P<sm>\d{1,2})\s*월\s*(?P<sd>\d{1,2})\s*일?\s*(?:부터|~|-)\s*"
    r"(?P<em>\d{1,2})\s*월\s*(?P<ed>\d{1,2})\s*일?"
)
DATE_SINGLE_PATTERN = re.compile(r"(?P<m>\d{1,2})\s*월\s*(?P<d>\d{1,2})\s*일?")
ISO_DATE_PATTERN = re.compile(r"(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})")
DISTRICT_PATTERN = re.compile(r"([가-힣]+(?:구|군))")
DONG_PATTERN = re.compile(r"([가-힣0-9]+(?:동|읍|면|리))")

BLOCKED_DONG_CONTEXT_PATTERNS = [
    re.compile(r"이동\s*가능"),
    re.compile(r"이동\s*가능한"),
    re.compile(r"이동\s*기준"),
    re.compile(r"이동\s*시간"),
    re.compile(r"도보\s*이동"),
    re.compile(r"대중교통\s*이동"),
    re.compile(r"자차\s*이동"),
    re.compile(r"지하철\s*이동"),
    re.compile(r"버스\s*이동"),
]

GENERIC_DONG_BLOCKLIST = {
    "이동", "도보이동", "대중교통이동", "자차이동", "버스이동", "지하철이동",
}
GENERIC_NON_MENU_TOKENS = {
    "추천", "추천해줘", "추천해주세요", "추천해 주세요",
    "알려줘", "알려주세요", "찾아줘", "찾아주세요",
    "맛집", "빵집", "베이커리", "카페", "디저트",
    "루트", "코스", "일정", "오픈런",
}


# =========================================================
# Public API
# =========================================================

def resolve_request_context(
    message: str,
    keyword: Optional[Any] = None,
    menu_keywords_set: Optional[Iterable[str]] = None,
    alias_reverse_map: Optional[Dict[str, str]] = None,
) -> ResolvedRequestContext:
    logs: List[str] = []
    message = (message or "").strip()
    keyword_dict = _normalize_keyword_dict(keyword)
    menu_kw_set = set(menu_keywords_set or set())
    alias_map = alias_reverse_map or {}

    # ── 0) Gemini 1차 파싱 ───────────────────────────────────
    gemini_loc: Optional[LocationFilter] = None
    gemini_transport = None
    gemini_dt: Optional[DateTimeConstraint] = None
    gemini_menu: List[str] = []

    gemini_result = _call_gemini_parse(message)
    if gemini_result:
        logs.append("🤖 Gemini 파싱 성공 — message 구조 분석 완료")
        gemini_loc, gemini_transport, gemini_dt, gemini_menu, g_logs = _apply_gemini_result(
            gemini_result, message, menu_kw_set, alias_map
        )
        logs.extend(g_logs)
    else:
        logs.append("ℹ️ Gemini 파싱 미사용 — 규칙 기반 파싱으로 진행")

    # ── 1) message 규칙 기반 파싱 (Gemini 미결 항목 보완) ───
    if gemini_loc is None:
        msg_loc, msg_loc_logs = _parse_location_from_message(message)
        logs.extend(msg_loc_logs)
    else:
        msg_loc = gemini_loc

    if gemini_transport is None:
        msg_transport, msg_transport_logs = _parse_transport_from_message(message)
        logs.extend(msg_transport_logs)
    else:
        msg_transport = gemini_transport

    if gemini_dt is None:
        msg_dt, msg_dt_logs = _parse_datetime_from_message(message)
        logs.extend(msg_dt_logs)
    else:
        msg_dt = gemini_dt

    if gemini_menu:
        msg_menu = gemini_menu
    else:
        msg_menu, msg_menu_logs = _extract_menu_keywords(
            text=message,
            menu_keywords_set=menu_kw_set,
        )
        logs.extend(msg_menu_logs)

    # ── 2) keyword fallback ──────────────────────────────────
    kw_loc, kw_loc_logs = _parse_location_from_keyword(keyword_dict)
    logs.extend(kw_loc_logs)

    kw_transport, kw_transport_logs = _parse_transport_from_keyword(keyword_dict)
    logs.extend(kw_transport_logs)

    kw_dt, kw_dt_logs = _parse_datetime_from_keyword(keyword_dict)
    logs.extend(kw_dt_logs)

    kw_menu, kw_menu_logs = _extract_keyword_menu_list(keyword_dict)
    logs.extend(kw_menu_logs)

    # ── 3) 우선순위 결정 ─────────────────────────────────────
    msg_has_location_hint = _message_has_location_hint(message)

    if msg_loc is not None:
        loc_filter = msg_loc
        logs.append("✅ 위치 결정: message 위치 우선 사용")
    elif msg_has_location_hint:
        loc_filter = None
        logs.append("⚠️ 위치 결정: message에 위치 단서 있으나 파싱 실패 — keyword 위치 무시")
    elif kw_loc is not None:
        loc_filter = kw_loc
        logs.append("✅ 위치 결정: keyword 위치 사용")
    else:
        loc_filter = None
        logs.append("ℹ️ 위치 결정: 위치 없음")

    if msg_transport is not None:
        transport_mode = msg_transport
        logs.append("✅ 이동수단 결정: message 이동수단 우선 사용")
    elif kw_transport is not None:
        transport_mode = kw_transport
        logs.append("✅ 이동수단 결정: keyword 이동수단 사용")
    else:
        transport_mode = None
        logs.append("ℹ️ 이동수단 결정: 기본값 사용")

    dt_constraint = _merge_datetime_constraint(primary=msg_dt, fallback=kw_dt)
    if _has_meaningful_datetime(msg_dt):
        logs.append("✅ 날짜 결정: message 날짜 우선 사용")
    elif _has_meaningful_datetime(kw_dt):
        logs.append("✅ 날짜 결정: keyword 날짜 사용")
    else:
        logs.append("ℹ️ 날짜 결정: 기본값 사용")

    menu_keywords = msg_menu if msg_menu else kw_menu
    if msg_menu:
        logs.append("✅ 키워드 결정: message 키워드 우선 사용")
    elif kw_menu:
        logs.append("✅ 키워드 결정: keyword 키워드 사용")
    else:
        logs.append("ℹ️ 키워드 결정: 명시 키워드 없음")

    if transport_mode is None:
        transport_mode = _resolve_transport_mode("transit_mixed")
        logs.append("🚉 기본 이동수단 적용: 대중교통(transit_mixed)")

    if dt_constraint is None:
        dt_constraint = _make_datetime_constraint()
        logs.append("🗓 기본 날짜 조건 적용: 제한 없음")

    query_type = _infer_query_type(message=message, menu_keywords=menu_keywords)
    intent_flags = _infer_intent_flags(message=message, menu_keywords=menu_keywords)

    effective_query = _build_effective_query(
        message=message,
        loc_filter=loc_filter,
        menu_keywords=menu_keywords,
        transport_mode=transport_mode,
        dt_constraint=dt_constraint,
    )
    search_queries = _build_search_queries(
        effective_query=effective_query,
        loc_filter=loc_filter,
        menu_keywords=menu_keywords,
        transport_mode=transport_mode,
        query_type=query_type,
    )

    logs.append(f"🧾 최종 location_filter: {loc_filter}")
    logs.append(
        "🕒 시간/날짜 파싱 결과: "
        f"start_date={getattr(dt_constraint, 'start_date', None)}, "
        f"end_date={getattr(dt_constraint, 'end_date', None)}, "
        f"start_time={getattr(dt_constraint, 'start_time', None)}, "
        f"end_time={getattr(dt_constraint, 'end_time', None)}"
    )

    return ResolvedRequestContext(
        original_message=message,
        keyword_dict=keyword_dict,
        effective_query=effective_query,
        loc_filter=loc_filter,
        dt_constraint=dt_constraint,
        transport_mode=transport_mode,
        menu_keywords=menu_keywords,
        search_queries=search_queries,
        query_type=query_type,
        intent_flags=intent_flags,
        logs=logs,
    )

    # 1) message 우선 파싱
    msg_loc, msg_loc_logs = _parse_location_from_message(message)
    logs.extend(msg_loc_logs)

    msg_transport, msg_transport_logs = _parse_transport_from_message(message)
    logs.extend(msg_transport_logs)

    msg_dt, msg_dt_logs = _parse_datetime_from_message(message)
    logs.extend(msg_dt_logs)

    msg_menu, msg_menu_logs = _extract_menu_keywords(
        text=message,
        menu_keywords_set=menu_kw_set,
        alias_reverse_map=alias_map,
    )
    logs.extend(msg_menu_logs)

    # 2) keyword fallback
    kw_loc, kw_loc_logs = _parse_location_from_keyword(keyword_dict)
    logs.extend(kw_loc_logs)

    kw_transport, kw_transport_logs = _parse_transport_from_keyword(keyword_dict)
    logs.extend(kw_transport_logs)

    kw_dt, kw_dt_logs = _parse_datetime_from_keyword(keyword_dict)
    logs.extend(kw_dt_logs)

    kw_menu, kw_menu_logs = _extract_keyword_menu_list(
        keyword_dict,
        menu_keywords_set=menu_kw_set,
        alias_reverse_map=alias_map,
    )
    logs.extend(kw_menu_logs)

    # 3) precedence: message 우선, 없으면 keyword
    if msg_loc is not None:
        loc_filter = msg_loc
        logs.append("✅ 위치 결정: message 위치 우선 사용")
    elif kw_loc is not None:
        loc_filter = kw_loc
        logs.append("✅ 위치 결정: keyword 위치 사용")
    else:
        loc_filter = None
        logs.append("ℹ️ 위치 결정: 위치 없음")

    if msg_transport is not None:
        transport_mode = msg_transport
        logs.append("✅ 이동수단 결정: message 이동수단 우선 사용")
    elif kw_transport is not None:
        transport_mode = kw_transport
        logs.append("✅ 이동수단 결정: keyword 이동수단 사용")
    else:
        transport_mode = None
        logs.append("ℹ️ 이동수단 결정: 기본값 사용")

    dt_constraint = _merge_datetime_constraint(primary=msg_dt, fallback=kw_dt)
    if _has_meaningful_datetime(msg_dt):
        logs.append("✅ 날짜 결정: message 날짜 우선 사용")
    elif _has_meaningful_datetime(kw_dt):
        logs.append("✅ 날짜 결정: keyword 날짜 사용")
    else:
        logs.append("ℹ️ 날짜 결정: 기본값 사용")

    menu_keywords = msg_menu if msg_menu else kw_menu
    if msg_menu:
        logs.append("✅ 키워드 결정: message 키워드 우선 사용")
    elif kw_menu:
        logs.append("✅ 키워드 결정: keyword 키워드 사용")
    else:
        logs.append("ℹ️ 키워드 결정: 명시 키워드 없음")

    if transport_mode is None:
        transport_mode = _resolve_transport_mode("transit_mixed")
        logs.append("🚉 기본 이동수단 적용: 대중교통(transit_mixed)")

    if dt_constraint is None:
        dt_constraint = _make_datetime_constraint()
        logs.append("🗓 기본 날짜 조건 적용: 제한 없음")

    query_type = _infer_query_type(message=message, menu_keywords=menu_keywords)
    intent_flags = _infer_intent_flags(message=message, menu_keywords=menu_keywords)

    effective_query = _build_effective_query(
        message=message,
        loc_filter=loc_filter,
        menu_keywords=menu_keywords,
        transport_mode=transport_mode,
        dt_constraint=dt_constraint,
    )
    search_queries = _build_search_queries(
        effective_query=effective_query,
        loc_filter=loc_filter,
        menu_keywords=menu_keywords,
        transport_mode=transport_mode,
        query_type=query_type,
    )

    logs.append(f"🧾 최종 location_filter: {loc_filter}")
    logs.append(
        "🕒 시간/날짜 파싱 결과: "
        f"start_date={getattr(dt_constraint, 'start_date', None)}, "
        f"end_date={getattr(dt_constraint, 'end_date', None)}, "
        f"start_time={getattr(dt_constraint, 'start_time', None)}, "
        f"end_time={getattr(dt_constraint, 'end_time', None)}"
    )

    return ResolvedRequestContext(
        original_message=message,
        keyword_dict=keyword_dict,
        effective_query=effective_query,
        loc_filter=loc_filter,
        dt_constraint=dt_constraint,
        transport_mode=transport_mode,
        menu_keywords=menu_keywords,
        search_queries=search_queries,
        query_type=query_type,
        intent_flags=intent_flags,
        logs=logs,
    )


def parse_request(
    message: str,
    keyword: Optional[Any] = None,
    menu_keywords_set: Optional[Iterable[str]] = None,
    alias_reverse_map: Optional[Dict[str, str]] = None,
) -> ResolvedRequestContext:
    return resolve_request_context(
        message=message,
        keyword=keyword,
        menu_keywords_set=menu_keywords_set,
        alias_reverse_map=alias_reverse_map,
    )


# =========================================================
# Keyword normalization
# =========================================================

def _normalize_keyword_dict(keyword: Optional[Any]) -> Dict[str, Any]:
    if keyword is None:
        return {}
    if isinstance(keyword, dict):
        return dict(keyword)

    data: Dict[str, Any] = {}
    for field_name in ("region", "city", "district", "startDate", "endDate", "keywords", "transport"):
        if hasattr(keyword, field_name):
            data[field_name] = getattr(keyword, field_name)
    return data


# =========================================================
# Location parsing
# =========================================================

def _normalize_city_value(value: Any) -> Optional[str]:
    s = _safe_text(value)
    if not s:
        return None
    return normalize_city(s) or CITY_ALIASES.get(s, s)


def _normalize_district_value(value: Any, city: Optional[str] = None) -> Optional[str]:
    s = _safe_text(value)
    if not s:
        return None
    normalized_city = normalize_city(city) if city else None
    return normalize_district(s, city=normalized_city) or s


def _infer_city_from_district_safe(district: Optional[str]) -> Optional[str]:
    if not district:
        return None
    return infer_city_from_district(district) or DISTRICT_TO_CITY_MAP.get(district)


def _infer_district_from_message_context(text: str, city: Optional[str], dong: Optional[str]) -> Optional[str]:
    if not text or not city or not dong:
        return None
    normalized_city = normalize_city(city) or city
    candidates = CITY_DISTRICT_MAP.get(normalized_city, []) or []
    for district in candidates:
        if district and district in text:
            return district
    return None


def _sanitize_text_for_location_parse(text: str) -> str:
    cleaned = str(text or "")
    for pat in BLOCKED_DONG_CONTEXT_PATTERNS:
        cleaned = pat.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _is_blocked_dong_candidate(token: Optional[str]) -> bool:
    token = _safe_text(token)
    if not token:
        return False
    compact = re.sub(r"\s+", "", token)
    if compact in GENERIC_DONG_BLOCKLIST:
        return True
    if compact.endswith("이동") and compact in GENERIC_DONG_BLOCKLIST:
        return True
    return False


def _extract_point_location_from_message(message: str) -> tuple[Optional[LocationFilter], List[str]]:
    logs: List[str] = []
    text = (message or "").strip()
    if not text:
        return None, logs

    try:
        loc_result = extract_location_from_query(text)
    except Exception as e:
        logs.append(f"⚠️ message point 위치 파싱 실패: {e}")
        return None, logs

    point_filter = loc_result[0] if isinstance(loc_result, tuple) else loc_result
    point_logs = loc_result[1] if isinstance(loc_result, tuple) and len(loc_result) > 1 else []
    if point_logs:
        logs.extend([str(x) for x in point_logs])

    if point_filter and getattr(point_filter, "kind", None) == "point":
        logs.append(
            "📍 message 위치 파싱: "
            f"kind=point, city={getattr(point_filter, 'city', None)}, "
            f"district={getattr(point_filter, 'district', None)}, "
            f"name={getattr(point_filter, 'name', None)}, "
            f"lat={getattr(point_filter, 'lat', None)}, lon={getattr(point_filter, 'lon', None)}, "
            f"radius_km={getattr(point_filter, 'radius_km', None)}"
        )
        return point_filter, logs
    return None, logs


def _parse_location_from_message(message: str) -> tuple[Optional[LocationFilter], List[str]]:
    logs: List[str] = []
    text = (message or "").strip()
    if not text:
        return None, logs

    point_loc, point_logs = _extract_point_location_from_message(text)
    logs.extend(point_logs)
    if point_loc is not None:
        return point_loc, logs

    parse_text = _sanitize_text_for_location_parse(text)

    district = None
    district_match = DISTRICT_PATTERN.search(parse_text)
    if district_match:
        district = district_match.group(1)

    dong = None
    dong_match = DONG_PATTERN.search(parse_text)
    if dong_match:
        cand = dong_match.group(1)
        if _is_blocked_dong_candidate(cand):
            logs.append(f"ℹ️ message 동/읍/면/리 후보 제외: '{cand}' (이동/일반 문맥)")
        else:
            dong = cand

    city = _find_city(text)

    if district:
        district = _normalize_district_value(district, city=city)
    if district and not city:
        city = _infer_city_from_district_safe(district)
    if district in SEOUL_DISTRICTS and not city:
        city = "서울"
    if city:
        city = _normalize_city_value(city)

    if dong and city and not district:
        inferred_district = _infer_district_from_message_context(parse_text, city, dong)
        if inferred_district:
            district = inferred_district
            logs.append(f"📍 message 위치 보강: dong='{dong}' -> district='{district}' (message context)")
        else:
            logs.append(f"ℹ️ message 위치 보강 실패: dong='{dong}', city='{city}' -> district 미확정")

    if dong and city:
        logs.append(f"📍 message 위치 파싱: kind=dong, city={city}, district={district}, name={dong}")
        return _make_location_filter(kind="dong", city=city, district=district, name=dong), logs
    if district:
        logs.append(f"📍 message 위치 파싱: kind=district, city={city}, district={district}, name={district}")
        return _make_location_filter(kind="district", city=city, district=district, name=district), logs
    if city:
        logs.append(f"📍 message 위치 파싱: kind=city, city={city}, district=None, name={city}")
        return _make_location_filter(kind="city", city=city, district=None, name=city), logs

    logs.append("ℹ️ message에서 위치를 찾지 못함")
    return None, logs


def _parse_location_from_keyword(keyword_dict: Dict[str, Any]) -> tuple[Optional[LocationFilter], List[str]]:
    logs: List[str] = []
    if not keyword_dict:
        return None, logs

    city = _normalize_city_value(keyword_dict.get("city") or keyword_dict.get("region"))
    district = _normalize_district_value(keyword_dict.get("district"), city=city)

    if district and not city:
        city = _infer_city_from_district_safe(district)
    if district and district in SEOUL_DISTRICTS and not city:
        city = "서울"

    if district:
        logs.append(f"📍 keyword 위치 보강: kind=district, city={city}, district={district}")
        return _make_location_filter(kind="district", city=city, district=district, name=district), logs
    if city:
        logs.append(f"📍 keyword 위치 보강: kind=city, city={city}")
        return _make_location_filter(kind="city", city=city, district=None, name=city), logs
    return None, logs


def _find_city(text: str) -> Optional[str]:
    raw = _safe_text(text)
    if not raw:
        return None
    best = None
    best_len = -1
    for alias, canonical in CITY_ALIASES.items():
        if alias and alias in raw and len(alias) > best_len:
            best = canonical
            best_len = len(alias)
    return normalize_city(best) if best else None


# =========================================================
# Transport parsing
# =========================================================

def _parse_transport_from_message(message: str) -> tuple[Optional[Any], List[str]]:
    logs: List[str] = []
    text = (message or "").strip().lower()
    if not text:
        return None, logs

    if any(token in text for token in CAR_TOKENS):
        logs.append("🚗 message 이동수단 인식: 자차(car)")
        return _resolve_transport_mode("car"), logs
    if any(token in text for token in WALK_TOKENS):
        logs.append("🚶 message 이동수단 인식: 도보(walk)")
        return _resolve_transport_mode("walk"), logs

    has_subway = any(token in text for token in SUBWAY_TOKENS)
    has_bus = any(token in text for token in BUS_TOKENS)
    if has_subway and has_bus:
        logs.append("🚉🚌 message 이동수단 인식: 지하철+버스 혼합(대중교통)")
        return _resolve_transport_mode("transit_mixed"), logs
    if any(token in text for token in TRANSIT_TOKENS):
        logs.append("🚉 message 이동수단 인식: 대중교통(transit_mixed)")
        return _resolve_transport_mode("transit_mixed"), logs
    if has_subway:
        logs.append("🚇 message 이동수단 인식: 지하철(subway)")
        return _resolve_transport_mode("subway"), logs
    if has_bus:
        logs.append("🚌 message 이동수단 인식: 버스(bus)")
        return _resolve_transport_mode("bus"), logs

    logs.append("ℹ️ message에서 이동수단을 찾지 못함")
    return None, logs


def _parse_transport_from_keyword(keyword_dict: Dict[str, Any]) -> tuple[Optional[Any], List[str]]:
    logs: List[str] = []
    raw = _safe_text(keyword_dict.get("transport"))
    if not raw:
        return None, logs
    norm = raw.lower().replace(" ", "")
    if raw in ("대중교통", "대중 교통") or norm in ("transit", "transit_mixed", "bus+subway", "subway+bus"):
        logs.append("🚉 keyword 이동수단 보강: transit_mixed")
        return _resolve_transport_mode("transit_mixed"), logs
    if raw in ("지하철", "전철") or norm == "subway":
        logs.append("🚇 keyword 이동수단 보강: subway")
        return _resolve_transport_mode("subway"), logs
    if raw == "버스" or norm == "bus":
        logs.append("🚌 keyword 이동수단 보강: bus")
        return _resolve_transport_mode("bus"), logs
    if raw in ("도보", "걸어서") or norm == "walk":
        logs.append("🚶 keyword 이동수단 보강: walk")
        return _resolve_transport_mode("walk"), logs
    if raw in ("자차", "차", "자동차") or norm == "car":
        logs.append("🚗 keyword 이동수단 보강: car")
        return _resolve_transport_mode("car"), logs
    logs.append(f"ℹ️ keyword 이동수단 해석 불가: {raw}")
    return None, logs


# =========================================================
# Date / time parsing
# =========================================================

def _parse_datetime_from_message(message: str) -> tuple[Optional[DateTimeConstraint], List[str]]:
    logs: List[str] = []
    text = (message or "").strip()
    if not text:
        return None, logs

    today = datetime.now().date()
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    start_time: Optional[time] = None
    end_time: Optional[time] = None

    if any(word in text for word in TODAY_WORDS):
        start_date = today
        end_date = today
    elif any(word in text for word in TOMORROW_WORDS):
        start_date = today + timedelta(days=1)
        end_date = today + timedelta(days=1)
    elif any(word in text for word in DAY_AFTER_TOMORROW_WORDS):
        start_date = today + timedelta(days=2)
        end_date = today + timedelta(days=2)

    range_match = DATE_RANGE_PATTERN.search(text)
    if range_match:
        sm = int(range_match.group("sm")); sd = int(range_match.group("sd"))
        em = int(range_match.group("em")); ed = int(range_match.group("ed"))
        year = today.year
        start_date = _safe_make_date(year, sm, sd)
        end_date = _safe_make_date(year, em, ed)

    if start_date is None:
        single_match = DATE_SINGLE_PATTERN.search(text)
        if single_match:
            m = int(single_match.group("m")); d = int(single_match.group("d"))
            start_date = _safe_make_date(today.year, m, d)
            end_date = start_date

    for pattern in TIME_RANGE_PATTERNS:
        m = pattern.search(text)
        if m:
            sh = int(m.group("sh")); eh = int(m.group("eh"))
            sm = int(m.groupdict().get("sm") or 0); em = int(m.groupdict().get("em") or 0)
            start_time = _safe_make_time(sh, sm)
            end_time = _safe_make_time(eh, em)
            break

    if start_time is None:
        tm = re.search(r"(오전|오후)?\s*(\d{1,2})\s*시", text)
        if tm:
            meridiem = tm.group(1)
            hour = int(tm.group(2))
            if meridiem == "오후" and hour < 12:
                hour += 12
            if meridiem == "오전" and hour == 12:
                hour = 0
            start_time = _safe_make_time(hour, 0)

    if any(word in text for word in NOW_WORDS) and start_time is None:
        now_dt = datetime.now()
        start_time = time(hour=now_dt.hour, minute=now_dt.minute)

    if not any([start_date, end_date, start_time, end_time]):
        logs.append("ℹ️ message에서 날짜/시간 조건을 찾지 못함")
        return None, logs

    logs.append("🗓 message 날짜/시간 파싱 성공")
    return _make_datetime_constraint(
        start_date=start_date,
        end_date=end_date,
        start_time=start_time,
        end_time=end_time,
    ), logs


def _parse_datetime_from_keyword(keyword_dict: Dict[str, Any]) -> tuple[Optional[DateTimeConstraint], List[str]]:
    logs: List[str] = []
    start_raw = _safe_text(keyword_dict.get("startDate"))
    end_raw = _safe_text(keyword_dict.get("endDate"))
    start_date = _parse_date_string(start_raw) if start_raw else None
    end_date = _parse_date_string(end_raw) if end_raw else None
    if not start_date and not end_date:
        return None, logs
    logs.append("🗓 keyword 날짜 보강 성공")
    return _make_datetime_constraint(
        start_date=start_date,
        end_date=end_date or start_date,
        start_time=None,
        end_time=None,
    ), logs


def _merge_datetime_constraint(primary: Optional[DateTimeConstraint], fallback: Optional[DateTimeConstraint]) -> Optional[DateTimeConstraint]:
    if primary is None and fallback is None:
        return None
    if primary is None:
        return fallback
    if fallback is None:
        return primary
    return _make_datetime_constraint(
        start_date=getattr(primary, "start_date", None) or getattr(fallback, "start_date", None),
        end_date=getattr(primary, "end_date", None) or getattr(fallback, "end_date", None),
        start_time=getattr(primary, "start_time", None) or getattr(fallback, "start_time", None),
        end_time=getattr(primary, "end_time", None) or getattr(fallback, "end_time", None),
    )


def _has_meaningful_datetime(dt_constraint: Optional[DateTimeConstraint]) -> bool:
    if dt_constraint is None:
        return False
    return any(getattr(dt_constraint, attr, None) is not None for attr in ("start_date", "end_date", "start_time", "end_time"))


def _parse_date_string(value: str) -> Optional[date]:
    if not value:
        return None
    iso = ISO_DATE_PATTERN.fullmatch(value)
    if iso:
        return _safe_make_date(int(iso.group("y")), int(iso.group("m")), int(iso.group("d")))
    single = DATE_SINGLE_PATTERN.fullmatch(value)
    if single:
        today = datetime.now().date()
        return _safe_make_date(today.year, int(single.group("m")), int(single.group("d")))
    return None


def _safe_make_date(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except Exception:
        return None


def _safe_make_time(h: int, m: int) -> Optional[time]:
    try:
        return time(h, m)
    except Exception:
        return None


# =========================================================
# Menu / intent parsing
# =========================================================

def _extract_menu_keywords(
    text: str,
    menu_keywords_set: Iterable[str],
    alias_reverse_map: Optional[Dict[str, str]] = None,
) -> tuple[List[str], List[str]]:
    logs: List[str] = []
    msg = (text or "").strip()
    if not msg:
        return [], logs

    alias_reverse_map = alias_reverse_map or {}

    normalized_msg = msg
    normalized_msg = re.sub(r"\btransit_mixed\b", " ", normalized_msg, flags=re.IGNORECASE)
    normalized_msg = re.sub(r"\bsubway\b", " ", normalized_msg, flags=re.IGNORECASE)
    normalized_msg = re.sub(r"\bbus\b", " ", normalized_msg, flags=re.IGNORECASE)
    normalized_msg = re.sub(r"\bwalk\b", " ", normalized_msg, flags=re.IGNORECASE)
    normalized_msg = re.sub(r"\bcar\b", " ", normalized_msg, flags=re.IGNORECASE)
    normalized_msg = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", normalized_msg)
    normalized_msg = re.sub(r"\s+", " ", normalized_msg).strip()

    normalized_set = sorted({str(x).strip() for x in menu_keywords_set if str(x).strip()}, key=len, reverse=True)

    found: List[str] = []
    for keyword in normalized_set:
        if keyword and keyword in normalized_msg:
            canonical = alias_reverse_map.get(keyword, keyword)
            found.append(canonical)

    for alias, canonical in alias_reverse_map.items():
        if alias and alias in normalized_msg:
            found.append(canonical)

    found = _dedupe_keep_order([x for x in found if x and x.replace(" ", "") not in {g.replace(" ", "") for g in GENERIC_NON_MENU_TOKENS}])

    if found:
        logs.append(f"🍞 message 키워드 인식: {found}")
    else:
        logs.append("ℹ️ message에서 메뉴 키워드를 찾지 못함")
    return found, logs


def _extract_keyword_menu_list(
    keyword_dict: Dict[str, Any],
    menu_keywords_set: Optional[Iterable[str]] = None,
    alias_reverse_map: Optional[Dict[str, str]] = None,
) -> tuple[List[str], List[str]]:
    logs: List[str] = []
    raw = keyword_dict.get("keywords")
    if not isinstance(raw, list):
        return [], logs

    menu_set = set(menu_keywords_set or set())
    alias_reverse_map = alias_reverse_map or {}

    found: List[str] = []
    for x in raw:
        token = _safe_text(x)
        if not token:
            continue
        token = alias_reverse_map.get(token, token)
        if menu_set and token not in menu_set:
            continue
        found.append(token)

    found = _dedupe_keep_order(found)
    if found:
        logs.append(f"🍞 keyword 키워드 보강: {found}")
    return found, logs


def _infer_query_type(message: str, menu_keywords: Sequence[str]) -> str:
    text = (message or "").strip()
    if any(token in text for token in KNOWLEDGE_HINTS) and not _contains_recommendation_words(text):
        return "knowledge"
    return "recommendation"


def _infer_intent_flags(message: str, menu_keywords: Sequence[str]) -> Dict[str, Any]:
    text = (message or "").strip()
    return {
        "is_flagship_tour": bool(re.search(r"성지순례|유명한곳|대표빵집|시그니처", text)),
        "has_menu_focus": len(menu_keywords) > 0,
        "is_route_request": bool(re.search(r"추천|코스|루트|일정|오픈런|투어", text)) or len(menu_keywords) > 0,
    }


def _contains_recommendation_words(text: str) -> bool:
    return any(token in (text or "") for token in RECOMMENDATION_HINTS)


# =========================================================
# Query builders
# =========================================================

def _build_effective_query(
    message: str,
    loc_filter: Optional[LocationFilter],
    menu_keywords: Sequence[str],
    transport_mode: Any,
    dt_constraint: DateTimeConstraint,
) -> str:
    parts: List[str] = []
    msg = _safe_text(message)
    if msg:
        parts.append(msg)

    if loc_filter is not None:
        if getattr(loc_filter, "name", None):
            name = _safe_text(getattr(loc_filter, "name", None))
            if name and name not in parts:
                parts.append(name)
        else:
            city = _safe_text(getattr(loc_filter, "city", None))
            district = _safe_text(getattr(loc_filter, "district", None))
            if city:
                parts.append(city)
            if district and district != city:
                parts.append(district)

    if menu_keywords:
        parts.extend([_safe_text(x) for x in menu_keywords if _safe_text(x)])

    mode_text = _transport_mode_to_query_token(transport_mode)
    if mode_text:
        parts.append(mode_text)

    sd = getattr(dt_constraint, "start_date", None)
    ed = getattr(dt_constraint, "end_date", None)
    if sd and ed:
        if sd == ed:
            parts.append(sd.isoformat())
        else:
            parts.append(f"{sd.isoformat()}~{ed.isoformat()}")

    return re.sub(r"\s+", " ", " ".join([p for p in parts if p])).strip()


def _build_search_queries(
    effective_query: str,
    loc_filter: Optional[LocationFilter],
    menu_keywords: Sequence[str],
    transport_mode: Any,
    query_type: str,
) -> List[str]:
    queries: List[str] = []
    if query_type == "knowledge":
        return [_safe_text(effective_query)] if _safe_text(effective_query) else []

    loc_parts: List[str] = []
    if loc_filter is not None:
        for v in [getattr(loc_filter, "name", None), getattr(loc_filter, "city", None), getattr(loc_filter, "district", None)]:
            s = _safe_text(v)
            if s and s not in loc_parts:
                loc_parts.append(s)

    menu_text = " ".join([_safe_text(x) for x in menu_keywords if _safe_text(x)])
    loc_text = " ".join(loc_parts).strip()

    if loc_text and menu_text:
        queries.append(f"{loc_text} {menu_text} 빵집")
        queries.append(f"{loc_text} {menu_text} 베이커리")
    elif loc_text:
        queries.append(f"{loc_text} 빵집")
    elif menu_text:
        queries.append(f"{menu_text} 빵집")

    compact = _safe_text(effective_query)
    if compact:
        queries.append(compact)

    mode_text = _transport_mode_to_query_token(transport_mode)
    if mode_text and not loc_text and not menu_text:
        queries.append(mode_text)

    return _dedupe_keep_order([q for q in queries if _safe_text(q)])[:5]


# =========================================================
# Small helpers
# =========================================================

def _safe_text(value: Any) -> str:
    if value is None:
        return ""
    try:
        return str(value).strip()
    except Exception:
        return ""


def _dedupe_keep_order(items: Iterable[str]) -> List[str]:
    seen = set()
    result: List[str] = []
    for item in items:
        token = _safe_text(item)
        if not token or token in seen:
            continue
        seen.add(token)
        result.append(token)
    return result


def _resolve_transport_mode(raw: str) -> Any:
    value = (raw or "").strip().lower()
    enum_map = {
        "walk": getattr(TransportMode, "WALK", "walk"),
        "bus": getattr(TransportMode, "BUS", "bus"),
        "subway": getattr(TransportMode, "SUBWAY", "subway"),
        "car": getattr(TransportMode, "CAR", "car"),
        "transit": getattr(TransportMode, "TRANSIT_MIXED", getattr(TransportMode, "TRANSIT", "transit_mixed")),
        "transit_mixed": getattr(TransportMode, "TRANSIT_MIXED", getattr(TransportMode, "TRANSIT", "transit_mixed")),
    }
    return enum_map.get(value, value or "transit_mixed")


def _transport_mode_to_query_token(mode: Any) -> str:
    value = _safe_text(getattr(mode, "value", mode)).lower()
    if value in ("transit", "transit_mixed"):
        return "대중교통"
    if value == "walk":
        return "도보"
    if value == "car":
        return "자차"
    if value == "subway":
        return "지하철"
    if value == "bus":
        return "버스"
    return ""


def _make_location_filter(kind: str, city: Optional[str], district: Optional[str], name: Optional[str]) -> LocationFilter:
    return LocationFilter(
        kind=kind,
        city=city,
        district=district,
        name=name,
        lat=None,
        lon=None,
        radius_km=None,
    )


def _make_datetime_constraint(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    start_time: Optional[time] = None,
    end_time: Optional[time] = None,
) -> DateTimeConstraint:
    try:
        return DateTimeConstraint(
            start_date=start_date,
            end_date=end_date,
            start_time=start_time,
            end_time=end_time,
        )
    except TypeError:
        return DateTimeConstraint(start_date, end_date, start_time, end_time)
