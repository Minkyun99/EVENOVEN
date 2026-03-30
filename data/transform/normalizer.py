"""
EvenOven 파이프라인 - Normalizer
역할: GCS raw place.jsonl 1건 → PostgreSQL bakery 스키마로 정규화

실제 raw 필드 기준 (place.jsonl):
  name, category, district, road_address, jibun_address, phone,
  business_hours_raw, kakao_rate, naver_rate, lat, lng,
  waiting, keyword, source, source_place_id, collected_at, raw

pip install requests python-dotenv
"""

import uuid
import re
import json
import time
import logging
import os
import requests
from datetime import datetime, timezone
from typing import Optional
from unidecode import unidecode

from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# ============================================================
# 환경변수
# ============================================================
VWORLD_API_KEY = os.getenv("VWORLD_API_KEY")
KAKAO_API_KEY  = os.getenv("KAKAO_API_KEY")

# ============================================================
# 상수
# ============================================================
EVENOVEN_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")  # 절대 변경 금지

DAY_MAP = {
    "parsed_hour_월": "monday",
    "parsed_hour_화": "tuesday",
    "parsed_hour_수": "wednesday",
    "parsed_hour_목": "thursday",
    "parsed_hour_금": "friday",
    "parsed_hour_토": "saturday",
    "parsed_hour_일": "sunday",
}

_ALLOWED_NAVER_CATEGORIES = {"베이커리", "빵집", "카페", "디저트", "케이크전문", "테이크아웃커피", "테마카페", "브런치카페"}


# ============================================================
# 1. UUID 생성
# ============================================================

def strip_unit_from_address(address: str) -> str:
    """
    UUID 생성 전용 주소 정규화 — 광역시/도 약칭 통일 + 층/호수/건물명 제거

    정책 2-7.3: 같은 건물 내 층·호수만 다른 경우 동일 영업장으로 판단
    예)
      "대구광역시 수성구 범어동 197-6 1층 101호"      → "대구 수성구 범어동 197-6"
      "경기도 수원시 영통구 영통동 994-5 롯데타워 5층" → "경기 수원시 영통구 영통동 994-5"
      "서울 마포구 와우산로 94, 2층"                  → "서울 마포구 와우산로 94"
      "인천 미추홀구 인주대로 380 1,2층"              → "인천 미추홀구 인주대로 380"
      "부산 동구 중앙대로 206 (초량동, 1층)"          → "부산 동구 중앙대로 206"

    주의: 이 함수의 반환값은 UUID 키 계산에만 사용한다.
          DB에 저장되는 road_address 원본은 그대로 유지한다.
    """
    _CITY_ABBREV = {
        "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구",
        "인천광역시": "인천", "광주광역시": "광주", "대전광역시": "대전",
        "울산광역시": "울산", "세종특별자치시": "세종",
        "경기도": "경기", "강원도": "강원", "강원특별자치도": "강원",
        "충청북도": "충북", "충청남도": "충남",
        "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남",
        "경상북도": "경북", "경상남도": "경남",
        "제주특별자치도": "제주",
    }

    if not address:
        return address

    result = address.strip()

    # 1. 광역시/도 약칭 정규화 (경기도→경기, 서울특별시→서울 등)
    parts = result.split()
    if parts and parts[0] in _CITY_ABBREV:
        parts[0] = _CITY_ABBREV[parts[0]]
        result = " ".join(parts)

    # 2. 괄호 내용 제거: (선학동, 아주아파트), (초량동,(1층)) 등 — 중첩 괄호 반복 처리
    prev = None
    while prev != result:
        prev = result
        result = re.sub(r'\s*\([^)]*\)', '', result)
    result = result.strip(')')

    # 3. 층/호수 제거 (순서 중요 — 긴 패턴부터)
    floor_patterns = [
        r"\s+지하[\d~지상]*\d+층.*$",      # 지하1층, 지하1~지상1층
        r"\s+[A-Za-z]?[\d,~]+층.*$",       # 1층, 1,2층, 1~2층, B1층
        r"\s+[A-Za-z]*\d+동\s+\d+호.*$",   # 101동 302호, B동 302호
        r"\s+[A-Za-z동]\d+호.*$",           # B101호
        r"\s+\d+호.*$",                     # 101호
        r"\s+[A-Za-z]+동\s*\d*$",           # A동, B동 등 말미 동 표기
    ]
    for pat in floor_patterns:
        result = re.sub(pat, "", result, flags=re.IGNORECASE)

    # 4. 번지 뒤 건물명/묘사어 제거: "994-5 롯데타워", "17 11g베이커리", "17 하나로마트 안" 등
    #    한글/영문 시작 + "숫자+한글/영문" 시작 모두 포함
    result = re.sub(r'(\s+\d+(?:-\d+)?)\s+(?:[가-힣A-Za-z]|\d+[가-힣A-Za-z]).*$', r'\1', result)

    # 5. 쉼표·점 이후 제거: ", 1층", ". 304동" 등 잔여 정보
    result = re.sub(r'[,\.]\s*.*$', '', result)

    return result.strip()


def clean_bakery_name(name: str) -> str:
    """이름에서 법인 표기 제거: (주), ㈜, 주식회사"""
    name = re.sub(r'\(주\)', '', name, flags=re.IGNORECASE)
    name = re.sub(r'㈜', '', name)
    name = re.sub(r'^주식회사\s*', '', name)
    return name.strip()


# 이름 끝 숫자를 제거해서 같은 주소의 지점을 병합할 브랜드 접두사 목록
# 예) 성심당대전역점1, 성심당대전역점2 → 성심당대전역점 (같은 UUID)
# 추가 필요 시 여기에 한 줄 추가 (소문자, 공백 제거 형태로)
_STRIP_DIGIT_NAMES = [
    "성심당",
]


def generate_bakery_id(name: str, road_address: str) -> str:
    """
    bakery id 생성 (UUID v5)
    동일한 name + 건물번지(층/호수 제거) → 항상 동일한 UUID (멱등성 보장)

    정책 2-7.3 반영: 같은 건물 내 층·호수만 다른 영업장은 동일 UUID 생성
    UUID 키에는 층/호수 제거 주소를 쓰고, DB 저장 원본은 normalize_place에서 별도 관리
    """
    name_norm    = re.sub(r"\s+", "", clean_bakery_name(name).lower())
    name_norm    = re.sub(r'\([^)]*\)', '', name_norm)  # 이름 괄호 제거: 히나타(HINATA) → 히나타
    if any(kw in name_norm for kw in _STRIP_DIGIT_NAMES):  # 브랜드별 끝 숫자 제거: 역점1 → 역점
        name_norm = re.sub(r'\d{1,2}$', '', name_norm)
    addr_for_key = strip_unit_from_address(road_address)
    addr_norm    = re.sub(r"\s+", "", addr_for_key.strip().lower())
    return str(uuid.uuid5(EVENOVEN_NAMESPACE, f"{name_norm}|{addr_norm}"))


def generate_review_id(bakery_id: str, source: str, source_review_id: str) -> str:
    """bakery_review id 생성 (UUID v5)"""
    return str(uuid.uuid5(EVENOVEN_NAMESPACE, f"{bakery_id}|{source}|{source_review_id}"))


def generate_slug(name: str) -> Optional[str]:
    """빵집 이름 → SEO/URL용 slug (로마자, 소문자, 하이픈 구분)"""
    if not name:
        return None
    text = unidecode(name).lower()
    text = re.sub(r'[^a-z0-9]+', '-', text)
    return text.strip('-')[:100] or None


# ============================================================
# 2. GCS 경로 파싱
# 경로 패턴: raw_data/raw/{source}/part={PART}/dt={YYYYMMDD}/{file}.jsonl
# ============================================================

def parse_gcs_path(gcs_path: str) -> dict:
    """GCS 경로에서 source, part, collected_at 추출"""
    pattern = r"raw/(?P<source>[^/]+)/part=(?P<part>\d+)/dt=(?P<dt>\d{8})/"
    match = re.search(pattern, gcs_path)
    if not match:
        raise ValueError(f"GCS 경로 파싱 실패: {gcs_path}")
    collected_at = datetime.strptime(match.group("dt"), "%Y%m%d").strftime("%Y-%m-%d")
    return {
        "source":       match.group("source"),
        "part":         int(match.group("part")),
        "collected_at": collected_at,
    }


# ============================================================
# 3. 클렌징 유틸
# ============================================================

def clean_address(address: str) -> str:
    """
    주소 클렌징
    - "복사" 문자열 제거 (네이버 UI 버그)
    - 앞뒤 공백 제거
    """
    if not address:
        return ""
    return address.replace("복사", "").strip()


def normalize_phone(phone: str) -> Optional[str]:
    """
    전화번호 정규화
    - 숫자와 하이픈만 남김
    - 예: "02 123 4567" → "02-123-4567"
    - 예: "024233628" → "02-423-3628" (포맷은 백엔드에서 처리, 여기선 정제만)
    """
    if not phone:
        return None
    # 숫자만 추출
    digits = re.sub(r"[^\d]", "", phone)
    if not digits:
        return None
    # 원본 하이픈 형식 있으면 유지, 없으면 숫자만 반환
    if "-" in phone:
        return re.sub(r"[^\d\-]", "", phone).strip("-")
    return digits


def clean_hour_value(val: str) -> Optional[str]:
    """
    영업시간 문자열에서 노이즈 제거 후 정제된 값 반환.

    처리 케이스:
    - "매일" 케이스: "22:00에 영업 종료 22시 0분에 영업 종료  08:00 - 22:00"
      → 시간 패턴만 추출 → "08:00 - 22:00"
    - 라스트오더: "11:00 - 22:00 | 21:15 라스트오더"
      → "11:00 - 22:00 (21:15 라스트오더)"
    - 노이즈 포함: "10:00 - 18:00 (- 소진시 조기 마감) (접기) (영업시간 수정 제안하기)"
      → "10:00 - 18:00"
    - 정기휴무: "정기휴무 (접기) (영업시간 수정 제안하기)"
      → "정기휴무"
    """
    _EMPTY_HOUR_VALS = {"정보 없음", "N/A", "없음"}
    if not val:
        return None
    val = val.strip()
    if val in _EMPTY_HOUR_VALS:
        return None
    # 라스트오더 추출 (시간 패턴 추출 전에 먼저 저장)
    lo_match = re.search(r'(\d{1,2}:\d{2})\s*라스트오더', val)
    last_order = f" ({lo_match.group(1)} 라스트오더)" if lo_match else ""
    # HH:MM - HH:MM 또는 HH:MM - 다음 날 HH:MM 패턴 추출
    m = re.search(r'\d{1,2}:\d{2}\s*-\s*(?:다음 날\s*)?\d{1,2}:\d{2}', val)
    if m:
        return m.group(0).strip() + last_order
    # 시간 패턴 없으면 (정기휴무 등) UI 노이즈만 제거
    val = re.sub(r'\s*\(접기\)', '', val)
    val = re.sub(r'\s*\(영업시간 수정 제안하기\)', '', val)
    # 네이버 날짜별 상태 주석 제거: (화(3/24)) (휴무), (03/24-03/31 휴무) 등
    val = re.sub(r'\s*\([^\)]*\d{1,2}/\d{1,2}[^\)]*\)', '', val)
    val = re.sub(r'\s*\((휴무|영업 중|브레이크타임)\)', '', val)
    return val.strip() or None


def convert_days_to_english(record: dict) -> dict:
    """parsed_hour_* 필드 → 영문 요일 필드로 변환 (노이즈 정제 포함)"""
    for ko, en in DAY_MAP.items():
        if ko in record:
            raw_val = record.pop(ko)
            record[en] = clean_hour_value(raw_val) if raw_val else None
    return record


_KO_DAY_ORDER = ["월", "화", "수", "목", "금", "토", "일"]
_KO_TO_EN = {
    "월": "monday", "화": "tuesday", "수": "wednesday", "목": "thursday",
    "금": "friday", "토": "saturday", "일": "sunday",
}


def _strip_date_suffix(token: str) -> str:
    """'화(3/24)' → '화' (날짜 접미사 제거)"""
    return re.sub(r'\(\d{1,2}/\d{1,2}\)$', '', token).strip()


def _expand_day_range(token: str) -> list:
    """"월-금" → ["월","화","수","목","금"], "토,일" → ["토","일"], "월" → ["월"], "화(3/24)" → ["화"]"""
    days = []
    for part in token.split(","):
        part = _strip_date_suffix(part.strip())
        if "-" in part:
            halves = part.split("-", 1)
            s, e = halves[0].strip(), halves[1].strip()
            if s in _KO_DAY_ORDER and e in _KO_DAY_ORDER:
                s_i = _KO_DAY_ORDER.index(s)
                e_i = _KO_DAY_ORDER.index(e)
                days.extend(_KO_DAY_ORDER[s_i:e_i + 1])
        elif part in _KO_TO_EN:
            days.append(part)
    return days


def fill_hours_from_raw(record: dict) -> dict:
    """
    business_hours_raw 파싱 → null인 요일 필드 보완.
    convert_days_to_english() 이후 호출. 기존 값은 덮어쓰지 않음.

    처리 패턴 (파이프 구분):
      "영업시간 | 매일 | 08:00 - 22:00"
      "영업시간 | 매일 | 11:00 - 22:00 | 21:15 라스트오더"
      "24시간 영업"
      "영업시간 | 월-금 | 09:00 - 18:00 | 토,일 | 정기휴무"
    """
    bh_raw = (record.get("business_hours_raw") or "").strip()
    if not bh_raw:
        return record

    all_days = list(_KO_TO_EN.values())

    # 24시간 영업
    if "24시간" in bh_raw:
        for day in all_days:
            if record.get(day) is None:
                record[day] = "00:00 - 24:00"
        return record

    # 파이프 구분 파싱
    tokens = [t.strip() for t in bh_raw.split("|")]
    tokens = [t for t in tokens if t and t != "영업시간"]
    if not tokens:
        return record

    # 매일 케이스: "매일"이 중간에 위치할 수 있음
    # 예) ["영업 중", "19:00에 영업 종료", "매일", "10:00 - 19:00", ...]
    if "매일" in tokens:
        idx = tokens.index("매일")
        time_val = clean_hour_value(" | ".join(tokens[idx + 1:]))
        if time_val:
            for day in all_days:
                if record.get(day) is None:
                    record[day] = time_val
        return record

    # 날짜 범위 휴무 감지: "03/24-03/31 휴무" → date_range = "03/24-03/31"
    date_range = None
    for t in tokens:
        m = re.match(r'(\d{1,2}/\d{1,2}-\d{1,2}/\d{1,2})\s+휴무', t)
        if m:
            date_range = m.group(1)
            break

    # 요일 범위 케이스: 토큰이 [요일, 시간, 요일, 시간, ...] 교대로 나열
    i = 0
    while i < len(tokens) - 1:
        original_token = tokens[i]
        has_date_suffix = bool(re.search(r'\(\d{1,2}/\d{1,2}\)$', original_token))
        expanded = _expand_day_range(original_token)
        if expanded:
            time_val = clean_hour_value(tokens[i + 1]) or tokens[i + 1].strip()
            # 날짜 접미사 있는 요일 토큰(화(3/24))이고 date_range가 있으면 기간 표시 추가
            if has_date_suffix and date_range and time_val in ("휴무", "정기휴무"):
                time_val = f"{time_val} ({date_range})"
            for ko_day in expanded:
                en_day = _KO_TO_EN[ko_day]
                if record.get(en_day) is None:
                    record[en_day] = time_val
            i += 2
        else:
            i += 1

    return record


# 플랫폼별 별점 스케일 정의 (확장 시 여기에만 추가)
# key: source 필드에 포함되는 식별자, value: 해당 플랫폼의 최대 별점
PLATFORM_MAX_SCORE: dict = {
    "kakao":        5.0,   # 카카오맵 (현재 유일하게 안정적으로 수집)
    # "mangoplate": 10.0,  # 망고플레이트 — 수집 복구 시 활성화
    # "siksin":      5.0,  # 식신        — 전처리 안정화 후 활성화
    # "google":      5.0,  # 구글        — 수집 추가 시 활성화
}


def normalize_platform_score(raw_score: float, source: str) -> Optional[float]:
    """플랫폼별 별점을 5점 만점으로 정규화. 미등록 source는 None 반환."""
    for key, max_score in PLATFORM_MAX_SCORE.items():
        if key in source:
            return round(raw_score / max_score * 5.0, 4)
    return None


def calculate_float_rate(rate_by_source: dict) -> Optional[float]:
    """
    float_rate 계산 — 플랫폼별 별점을 5점 만점 정규화 후 단순 평균.

    현재 수집 가능 플랫폼:
      - 카카오맵: 별점 O (5점 만점, 그대로 사용)
      - 네이버  : 별점 X (서비스 종료 -> text_rate로만 활용)
      - 망고플레이트 등: 수집 불안정 -> PLATFORM_MAX_SCORE 비활성화 상태

    플랫폼 추가 시:
      1. PLATFORM_MAX_SCORE에 항목 추가
      2. 이 함수는 변경 불필요

    Args:
        rate_by_source: {"kakao_place": 4.2, "naver_place": None, ...}
    Returns:
        5점 만점 float_rate. 유효한 플랫폼이 없으면 None.
    """
    normalized = []
    for source, raw_score in rate_by_source.items():
        if raw_score is None:
            continue
        try:
            score = normalize_platform_score(float(raw_score), source)
        except (ValueError, TypeError):
            continue
        if score is not None:
            normalized.append(score)

    if not normalized:
        return None
    return round(sum(normalized) / len(normalized), 2)


# ============================================================
# 4. vworld Geocoding API
# https://www.vworld.kr/dev/v4dv_geocoderguide2_s001.do
# ============================================================

def _clean_address_for_geocoding(address: str) -> str:
    """Geocoding API 전송 전 쉼표·괄호 뒤 상세주소(층, 호수 등) 제거."""
    return re.split(r"[,(（]", address)[0].strip()


def get_coordinates(address: str, retries: int = 3) -> tuple[Optional[float], Optional[float]]:
    """
    vworld Geocoding API로 주소 → 위경도 변환.
    NOT_FOUND 시 카카오 로컬 API로 fallback.

    Returns:
        (latitude, longitude) 또는 실패 시 (None, None)
    """
    if not address:
        return None, None

    clean_addr = _clean_address_for_geocoding(address)

    # 1차: vworld
    if VWORLD_API_KEY:
        lat, lng = _get_coordinates_vworld(clean_addr, retries)
        if lat is not None:
            return lat, lng
        logger.debug(f"vworld 실패 → 카카오 fallback: {clean_addr}")
    else:
        logger.debug("VWORLD_API_KEY 없음 → 카카오로 바로 시도")

    # 2차: 카카오 fallback
    if KAKAO_API_KEY:
        return _get_coordinates_kakao(clean_addr)

    return None, None


def _get_coordinates_vworld(address: str, retries: int = 3) -> tuple[Optional[float], Optional[float]]:
    """vworld Geocoding API 호출."""
    url = "https://api.vworld.kr/req/address"
    params = {
        "service":  "address",
        "request":  "getcoord",
        "version":  "2.0",
        "crs":      "epsg:4326",
        "address":  address,
        "refine":   "true",
        "simple":   "false",
        "format":   "json",
        "type":     "road",
        "key":      VWORLD_API_KEY,
    }

    for attempt in range(retries):
        try:
            resp = requests.get(url, params=params, timeout=5)
            resp.raise_for_status()
            data = resp.json()
            status = data.get("response", {}).get("status")

            if status == "OK":
                point = data["response"]["result"]["point"]
                return float(point["y"]), float(point["x"])
            elif status == "NOT_FOUND":
                logger.warning(f"vworld NOT_FOUND: {address}")
                return None, None
            else:
                logger.warning(f"vworld 응답 이상 (status={status}): {address}")
                return None, None

        except requests.exceptions.Timeout:
            logger.warning(f"vworld 타임아웃 ({attempt+1}/{retries}): {address}")
            time.sleep(1 * (attempt + 1))
        except requests.exceptions.RequestException as e:
            logger.error(f"vworld 요청 실패: {e}")
            return None, None

    logger.error(f"vworld 최종 실패 ({retries}회): {address}")
    return None, None


def _get_coordinates_kakao(address: str) -> tuple[Optional[float], Optional[float]]:
    """카카오 로컬 API로 주소 → 위경도 변환."""
    url = "https://dapi.kakao.com/v2/local/search/address.json"
    headers = {"Authorization": f"KakaoAK {KAKAO_API_KEY}"}
    params  = {"query": address, "analyze_type": "similar"}

    try:
        resp = requests.get(url, headers=headers, params=params, timeout=5)
        resp.raise_for_status()
        documents = resp.json().get("documents", [])
        if documents:
            doc = documents[0]
            lat = float(doc["y"])
            lng = float(doc["x"])
            logger.info(f"카카오 geocoding 성공: {address} → ({lat}, {lng})")
            return lat, lng
        logger.warning(f"카카오 NOT_FOUND: {address}")
        return None, None
    except requests.exceptions.RequestException as e:
        logger.error(f"카카오 geocoding 요청 실패: {e}")
        return None, None


# ============================================================
# 5. place.jsonl 레코드 정규화 (메인)
# ============================================================

def normalize_place(record: dict, gcs_path: str) -> Optional[dict]:
    """
    raw place.jsonl 레코드 1건 → bakery 테이블 스키마로 정규화

    raw 필드 매핑:
      lat/lng          → latitude/longitude
      kakao_rate       → kakao_rate (그대로)
      naver_rate       → naver_rate (그대로)
      kakao_rate / naver_rate → raw_data JSON에 보관 (ERD 외 필드)
      source_place_id  → source_place_id
      raw              → 제외 (검색 경로 로그, 적재 불필요)
      collected_at     → GCS 경로에서 추출 (raw의 ISO timestamp 아님)
    """
    meta = parse_gcs_path(gcs_path)

    road_address  = clean_address(record.get("road_address") or "")
    jibun_address = clean_address(record.get("jibun_address") or "")
    name          = clean_bakery_name((record.get("name") or "").strip())

    # ── 네이버 카테고리 필터 ──────────────────────────────────
    # naver_place source일 때 허용 카테고리 아니면 드롭 (null은 통과)
    if meta["source"] == "naver_place":
        naver_cat = record.get("naver_category")
        if naver_cat is not None:
            cats = {c.strip() for c in naver_cat.split(",")}
            if not cats & _ALLOWED_NAVER_CATEGORIES:
                logger.warning(f"카테고리 필터링: {name} / {naver_cat}")
                return None
    # ─────────────────────────────────────────────────────────

    # ── 위치 불일치 필터 ──────────────────────────────────────
    # seed 위치와 수집 위치가 번지 수준(4토큰)에서 다르면 드롭 (분점 포함)
    _CITY_ABBREV = {
        "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구",
        "인천광역시": "인천", "광주광역시": "광주", "대전광역시": "대전",
        "울산광역시": "울산", "세종특별자치시": "세종",
        # 도(道) — kakao/naver는 "경기" 등 약칭 사용, seed는 "경기도" 전체 이름 사용
        "경기도": "경기", "강원도": "강원", "강원특별자치도": "강원",
        "충청북도": "충북", "충청남도": "충남",
        "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남",
        "경상북도": "경북", "경상남도": "경남",
        "제주특별자치도": "제주",
    }

    def _normalize_lot(lot: str) -> str:
        """번지 영패딩 제거: 0037-0001 → 37-1, 0214 → 214"""
        return "-".join(
            str(int(p)) if p.isdigit() else p for p in lot.split("-")
        )

    def _normalize_addr(addr: str) -> str:
        """위치 비교용 주소 정규화
        - 광역시/도 약칭 통일
        - 행정동 번호 제거: 수내1동 → 수내동, 산곡2동 → 산곡동
        - 번지 영패딩 제거 (모든 토큰): 0037-0001 → 37-1, 0214 → 214
        - 부번 0 제거: 32-0 → 32
        - 부번 제거 (기번만 비교): 146-2 → 146, 219-3 → 219
        """
        parts = addr.split()
        if not parts:
            return addr
        if parts[0] in _CITY_ABBREV:
            parts[0] = _CITY_ABBREV[parts[0]]
        normalized = []
        for p in parts:
            # 행정동 번호 제거: 수내1동 → 수내동 (단, 삼덕동3가 등 '가' 형식은 유지)
            p = re.sub(r'^(.+?)\d+(동)$', r'\1\2', p)
            # 번지 형식(숫자[-숫자]) 처리
            if re.match(r'^\d[\d-]*$', p):
                p = _normalize_lot(p)       # 영패딩 제거: 0037-0001 → 37-1
                p = p.split('-')[0]         # 부번 제거: 146-2 → 146, 32-0 → 32
            normalized.append(p)
        return " ".join(normalized)

    def _jibun_prefix(addr: str, n: int = 4) -> str:
        parts = _normalize_addr(addr or "").split()
        return " ".join(parts[:n]) if len(parts) >= n else " ".join(parts)

    seed          = (record.get("raw") or {}).get("seed") or {}
    seed_name     = (seed.get("name") or "").strip()
    seed_jibun    = (seed.get("jibun_address") or "").strip()
    seed_road     = (seed.get("road_address") or "").strip()
    seed_district = (seed.get("district") or "").strip()
    coll_jibun    = jibun_address   # clean_address() 적용된 변수
    coll_road     = road_address    # clean_address() 적용된 변수
    coll_district = (record.get("district") or "").strip()

    seed_loc = (_jibun_prefix(seed_jibun) if seed_jibun
                else _jibun_prefix(seed_road) if seed_road
                else seed_district)
    coll_loc = (_jibun_prefix(coll_jibun) if coll_jibun
                else _jibun_prefix(coll_road) if coll_road
                else coll_district)
    # seed_loc 마지막 토큰이 "0" 이고 시+구/동 수준(3토큰 이상)이면 위치 불명 → 비교 생략
    _seed_parts = seed_loc.split() if seed_loc else []
    _seed_loc_unknown = len(_seed_parts) >= 3 and _seed_parts[-1] == "0"

    if seed_loc and coll_loc and seed_loc != coll_loc and not _seed_loc_unknown:
        logger.warning(
            f"위치 불일치 필터링: 수집={name}/{coll_loc} vs 시드={seed_name}/{seed_loc}"
        )
        return None
    # ─────────────────────────────────────────────────────────

    # UUID v5 생성
    bakery_id = generate_bakery_id(name, road_address)

    # 요일 한글 → 영문 (원본 보호를 위해 복사)
    record = convert_days_to_english(dict(record))
    # business_hours_raw 파싱으로 null 요일 보완 (매일/24시간/요일범위)
    record = fill_hours_from_raw(record)

    # 위경도: raw에 있으면 그대로, 없으면 vworld API 호출
    lat = record.get("lat") or record.get("latitude")
    lng = record.get("lng") or record.get("longitude")
    if lat is None or lng is None:
        lat, lng = get_coordinates(road_address)
        if lat is None and jibun_address:
            lat, lng = get_coordinates(jibun_address)

    # 플랫폼별 raw 별점 수집 (source 키: record에 있는 모든 *_rate 필드)
    # 현재 수집 가능: kakao_rate (5점 만점)
    # naver_rate: 별점 서비스 종료, 과거 데이터에만 존재
    rate_by_source = {
        meta["source"]: record.get("kakao_rate"),           # 카카오맵 source
    }
    # naver 과거 데이터 호환 (있으면 포함)
    if record.get("naver_rate") is not None:
        rate_by_source["naver_place"] = record.get("naver_rate")

    float_rate = calculate_float_rate(rate_by_source)

    # keyword: 수집팀이 JSON string으로 전달 → list로 파싱
    kw_raw = record.get("keyword")
    if isinstance(kw_raw, str):
        try:
            kw_raw = json.loads(kw_raw)
        except Exception:
            kw_raw = []
    review_keywords = kw_raw or []

    # raw_data: 원본 별점 전체 보관 (추적/디버깅용) + review_keywords (수집팀 추가 필드)
    raw_rates = {k: v for k, v in {
        "kakao_rate":      record.get("kakao_rate"),
        "naver_rate":      record.get("naver_rate"),
        "review_keywords": review_keywords,
    }.items() if v is not None and v != []}

    now = datetime.now(timezone.utc).isoformat()

    return {
        "id":                   bakery_id,
        "name":                 name,
        "category":             record.get("category"),
        "district":             record.get("district"),
        "road_address":         road_address,
        "jibun_address":        jibun_address,
        "phone":                normalize_phone(record.get("phone")),

        # 외부 링크 (Merger 단계에서 naver_place 소스로부터 채워짐)
        "url":                  record.get("url"),
        "slug":                 generate_slug(name),

        # 좌표
        "latitude":             float(lat) if lat is not None else None,
        "longitude":            float(lng) if lng is not None else None,

        # 영업시간
        "business_hours_raw":   record.get("business_hours_raw"),
        "monday":               record.get("monday"),
        "tuesday":              record.get("tuesday"),
        "wednesday":            record.get("wednesday"),
        "thursday":             record.get("thursday"),
        "friday":               record.get("friday"),
        "saturday":             record.get("saturday"),
        "sunday":               record.get("sunday"),

        # 평점
        # float_rate: 플랫폼별 별점 5점 만점 정규화 후 평균 (파이프라인 계산)
        # text_rate / rating / user_rate: AI팀 및 백엔드 담당
        "float_rate":           float_rate,

        # raw_data: 원본 별점 보관 + AI 결과 적재 전 초기 구조
        "raw_data":             json.dumps(raw_rates, ensure_ascii=False),

        # 수집 메타 (파이프라인 추적용)
        "source":               meta["source"],
        "source_place_id":      record.get("source_place_id"),
        "collected_at":         meta["collected_at"],

        "created_at":           now,
        "updated_at":           now,
    }


# ============================================================
# 6. review.jsonl 레코드 정규화
# ============================================================

def normalize_review(record: dict, bakery_id: str, source: str, gcs_path: str = None) -> Optional[dict]:
    """
    raw review.jsonl 레코드 1건 → bakery_review 테이블 스키마로 정규화

    소스별 필드명 차이:
      네이버: review_content, score_original, visit_details.{time_of_visit, waiting_time,
              purpose_1, visitor_type_1, date, day, reservation_status}
      카카오: review_text, review_score (waiting_time 없음 → null)
              → seed_name / raw 는 크롤러 메타, 적재 불필요
    """
    # 카카오맵 블로그 리뷰 제외 (review_score 없으면 블로그 리뷰로 간주)
    if source == "kakao_map" and record.get("review_score") is None:
        return None

    visit = record.get("visit_details") or {}
    source_review_id = record.get("source_review_id") or record.get("id") or ""

    review_id = generate_review_id(bakery_id, source, source_review_id)

    # 소스별 필드명 통합
    content = record.get("review_content") or record.get("review_text")
    if content:
        content = re.sub(r'\s*(접기|더보기|펼치기)\s*', ' ', content).strip()
    raw_score = record.get("score_original") if record.get("score_original") is not None else record.get("review_score")
    try:
        score = float(raw_score) if raw_score is not None else None
    except (ValueError, TypeError):
        score = None

    # waiting_time: visit_details 내부 문자열, 유효값 외 무시
    _VALID_WAITING_TIMES = {"바로 입장", "10분 이내", "30분 이내", "30분 이상", "1시간 이상", "2시간 이상"}
    _raw_waiting = visit.get("waiting_time")
    if _raw_waiting and _raw_waiting not in _VALID_WAITING_TIMES:
        logger.debug(f"waiting_time 무효값 무시: {_raw_waiting!r}")
        _raw_waiting = None
    waiting_time = _raw_waiting

    # visit_date 파싱
    visit_date = None
    raw_date = visit.get("date")
    if raw_date:
        try:
            visit_date = datetime.strptime(str(raw_date), "%Y-%m-%d").date().isoformat()
        except (ValueError, TypeError):
            pass

    # collected_at: GCS 경로에서 추출, 실패 시 레코드 직접 필드(카카오) 폴백
    collected_at = None
    if gcs_path:
        try:
            collected_at = parse_gcs_path(gcs_path)["collected_at"]
        except ValueError:
            pass
    if collected_at is None and record.get("collected_at"):
        collected_at = str(record["collected_at"])[:10]  # ISO timestamp → DATE

    now = datetime.now(timezone.utc).isoformat()

    return {
        "id":                 review_id,
        "bakery_id":          bakery_id,
        "source":             source,
        "content":            content,
        "score":              score,
        # visit_details 하위 필드
        "visit_date":         visit_date,
        "visit_day":          visit.get("day"),
        "time_of_visit":      visit.get("time_of_visit"),
        "reservation_status": visit.get("reservation_status"),
        "waiting_time":       waiting_time,
        "purpose":            visit.get("purpose_1"),
        "visitor_type":       visit.get("visitor_type_1"),
        # 수집 메타
        "source_review_id":   source_review_id,
        "collected_at":       collected_at,
        "created_at":         now,
        "updated_at":         now,
    }


# ============================================================
# 동작 확인용 샘플 실행
# ============================================================

if __name__ == "__main__":
    import json

    # place.jsonl 샘플
    sample_place = {
        "name": "성심당 본점",
        "category": "제과점영업",
        "district": "대전 중구",
        "road_address": "대전 중구 대종로480번길 15복사",
        "jibun_address": "대전 중구 은행동 232복사",
        "phone": "042-256-6000",
        "business_hours_raw": "영업시간 | 매일 | 08:00 - 22:00",
        "kakao_rate": 4.8,
        "naver_rate": 4.6,
        "lat": None,
        "lng": None,
        "waiting": None,
        "keyword": None,
        "source": "naver_place",
        "naver_category": "베이커리,카페",  # 허용 카테고리 → 통과
        "source_place_id": "abc123",
        "collected_at": "2026-03-05T00:00:00+00:00",
        "raw": {},
        "월요일": "08:00 - 22:00",
        "화요일": "08:00 - 22:00",
    }
    # 카테고리 필터 드롭 케이스 확인용
    sample_place_filtered = {**sample_place, "name": "이상한식당", "naver_category": "한식"}
    filtered = normalize_place(sample_place_filtered, gcs_path)
    print(f"=== 카테고리 필터 테스트 ===")
    print(f"한식 카테고리 드롭 여부: {filtered is None}")  # True 기대
    gcs_path = "raw_data/raw/naver_place/part=0/dt=20260305/place.jsonl"

    result = normalize_place(sample_place, gcs_path)
    print("=== normalize_place 출력 ===")
    print(json.dumps(result, ensure_ascii=False, indent=2))

    # review 샘플
    sample_review = {
        "review_content": "빵이 정말 맛있어요! 소금빵 강추",
        "score_original": 5,
        "visit_details": {
            "time_of_visit": "점심에 방문",
            "waiting_time": "바로 입장",
            "purpose_1": "데이트, 나들이",
            "visitor_type_1": "연인·배우자",
            "date": "2025-10-13",
            "day": "월요일",
        }
    }

    review_result = normalize_review(sample_review, result["id"], "naver_place")
    print("\n=== normalize_review 출력 ===")
    print(json.dumps(review_result, ensure_ascii=False, indent=2))

    # 멱등성 확인
    result2 = normalize_place(sample_place, gcs_path)
    print(f"\n=== 멱등성 확인 ===")
    print(f"동일 UUID: {result['id'] == result2['id']}")
