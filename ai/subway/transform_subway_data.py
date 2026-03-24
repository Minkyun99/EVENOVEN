"""
전체_도시철도역사정보 Excel → 호선별 역 정보 JSON 변환기

사용법:
    python transform_subway_data.py <input.xlsx> [output.json]

- output.json 기본값: subway_transfer_grouped.json (스크립트와 같은 디렉터리)
- 재실행 시 (역명, 노선) 키가 이미 있으면 건너뛰고, 신규 항목만 추가 (idempotent)

Excel 컬럼 순서 (0-indexed):
    0  역번호
    1  역명
    2  노선번호
    3  노선명
    4  영문역명
    5  일문역명
    6  환승여부   (환승역 / 일반역)
    7  환승노선번호
    8  환승노선
    9  위도
    10 경도
    11 운영기관
    12 역도로명주소
    13 대표전화번호
    14 데이터기준일자
"""

import json
import logging
import os
import re
import sys
import traceback

import openpyxl

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s",
)

# ── 열 인덱스 ─────────────────────────────────────────────────────────────
_COL_NAME = 1
_COL_LINE = 3
_COL_TRANSFER_LINES = 8
_COL_LAT = 9
_COL_LNG = 10
_COL_ADDRESS = 12

# ── 미개통 역 예외 목록 (역명, 노선명) ────────────────────────────────────
# 확정된 미개통 역은 아래에 추가하세요.
_NOT_OPERATIONAL: set[tuple[str, str]] = {
    # ("삼성", "GTX-A"),
}

# ── 노선명 정규화 ─────────────────────────────────────────────────────────

# "광역철도 경의중앙" 처럼 약칭으로 끝나는 경우 완전한 노선명으로 완성
_ABBR_TO_LINE: dict[str, str] = {
    "경의중앙": "경의중앙선",
    "공항": "공항철도",
    "분당": "분당선",
    "경춘": "경춘선",
}

# 지역 접두사 + 분류어 제거용 정규식
# 예) "수도권 광역철도", "서울 도시철도", "경량도시철도", "수도권 전절" 등
_PREFIX_RE = re.compile(
    r"^(?:수도권|서울)?\s*(?:광역철도|도시철도|경량도시철도|전절|전철)\s+"
)
_PREFIX_PLAIN_RE = re.compile(
    r"^(?:광역철도|경량도시철도|도시철도)\s+"
)


def _normalize_single_line(raw: str) -> str:
    """단일 노선명 원시 문자열을 정제된 노선명으로 변환."""
    name = raw.strip()
    if not name or name == "-":
        return ""

    # 1. 인천 계열: 인천[도시철도|지하철]?N호선 → 인천N호선
    m = re.match(r"^인천\s*(?:도시철도|지하철)?\s*(\d+)호선$", name)
    if m:
        return f"인천{m.group(1)}호선"

    # 2. 대구 계열: 대구[도시철도]N호선 → 대구N호선
    m = re.match(r"^대구\s*도시철도\s*(\d+)호선$", name)
    if m:
        return f"대구{m.group(1)}호선"

    # 3. 부산 계열: 부산[도시철도|경량도시철도]N호선 → 부산N호선
    m = re.match(r"^부산\s*(?:도시철도|경량도시철도)\s*(\d+)호선$", name)
    if m:
        return f"부산{m.group(1)}호선"

    # 4. "수도권 광역철도 …" / "서울 도시철도 …" 등 지역+분류어 제거
    m = _PREFIX_RE.match(name)
    if m:
        remaining = name[m.end():]
        return _ABBR_TO_LINE.get(remaining, remaining)

    # 5. 지역 없이 분류어만 있는 경우: "광역철도 …", "경량도시철도 …"
    m = _PREFIX_PLAIN_RE.match(name)
    if m:
        remaining = name[m.end():]
        return _ABBR_TO_LINE.get(remaining, remaining)

    # 6. 이미 깨끗한 이름 → 그대로
    return name


def _parse_transfer_lines(raw_cell: str, self_line: str) -> list[str]:
    """
    환승노선 셀 값을 파싱하여 정제된 환승 노선명 리스트 반환.

    셀 내 구조:
      - "+" 로 항목 구분
      - 각 항목은 "역명  노선정보" 또는 "노선정보" 형태
      - 노선정보 안에 ", " 또는 "\\n" 으로 복수 노선이 들어오는 경우 있음
    """
    if not raw_cell or str(raw_cell).strip() == "-":
        return []

    result: list[str] = []

    for part in str(raw_cell).split("+"):
        part = part.strip()
        if not part:
            continue

        # "역명  노선정보" → 노선정보만 추출
        if "  " in part:
            line_info = part.split("  ", 1)[1].strip()
        else:
            line_info = part

        # 콤마·줄바꿈으로 복수 노선이 있는 경우 분리
        for sub in re.split(r"[,\n]+", line_info):
            normalized = _normalize_single_line(sub)
            if normalized and normalized != self_line and normalized not in result:
                result.append(normalized)

    return result


# ── 메인 변환 로직 ────────────────────────────────────────────────────────

def transform(input_xlsx: str, output_json: str) -> dict[str, int]:
    """
    Excel을 읽어 JSON을 생성(또는 기존 JSON에 신규 항목 추가).

    Returns:
        {"added": 추가된 역 수, "skipped": 건너뛴 역 수, "total_lines": 호선 수}
    """
    # 기존 JSON 로드 (있으면)
    if os.path.exists(output_json):
        logging.info("기존 JSON 로드: %s", output_json)
        with open(output_json, encoding="utf-8") as f:
            existing: dict[str, list] = json.load(f)
    else:
        logging.info("새 JSON 파일로 시작합니다.")
        existing = {}

    # 기존 (역명, 노선) 키 집합 — 중복 체크용
    existing_keys: set[tuple[str, str]] = {
        (station["station_name"], station["line"])
        for stations in existing.values()
        for station in stations
    }

    added = 0
    skipped = 0

    logging.info("Excel 읽는 중: %s", input_xlsx)
    wb = openpyxl.load_workbook(input_xlsx, read_only=True, data_only=True)
    # 데이터 시트: 첫 번째 시트 사용
    ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    next(rows)  # 헤더 행 건너뜀

    for row in rows:
        station_name = row[_COL_NAME]
        line_name = row[_COL_LINE]

        if not station_name or not line_name:
            continue

        station_name = str(station_name).strip()
        line_name = str(line_name).strip()

        # 중복 체크
        key = (station_name, line_name)
        if key in existing_keys:
            skipped += 1
            continue

        # 위도/경도 (없으면 None)
        lat = row[_COL_LAT]
        lng = row[_COL_LNG]
        lat = float(lat) if lat is not None else None
        lng = float(lng) if lng is not None else None

        # 주소
        address = str(row[_COL_ADDRESS]).strip() if row[_COL_ADDRESS] else ""

        # 환승 노선 파싱
        available_transfers = _parse_transfer_lines(row[_COL_TRANSFER_LINES], line_name)

        # 미개통 여부
        is_operational = (station_name, line_name) not in _NOT_OPERATIONAL

        station_obj = {
            "station_name": station_name,
            "line": line_name,
            "address": address,
            "lat": lat,
            "lng": lng,
            "is_operational": is_operational,
            "available_transfers": available_transfers,
        }

        existing.setdefault(line_name, []).append(station_obj)
        existing_keys.add(key)
        added += 1

    wb.close()

    logging.info("JSON 저장 중: %s", output_json)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=4)

    return {"added": added, "skipped": skipped, "total_lines": len(existing)}


# ── CLI 진입점 ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("사용법: python transform_subway_data.py <input.xlsx> [output.json]")
        sys.exit(1)

    input_file = sys.argv[1]
    output_file = (
        sys.argv[2]
        if len(sys.argv) > 2
        else os.path.join(os.path.dirname(__file__), "subway_transfer_grouped.json")
    )

    if not os.path.exists(input_file):
        logging.error("파일을 찾을 수 없습니다: %s", input_file)
        sys.exit(1)

    try:
        result = transform(input_file, output_file)
        logging.info(
            "완료: 추가 %d개, 건너뜀 %d개, 총 호선 %d개 -> %s",
            result["added"], result["skipped"], result["total_lines"], output_file,
        )
    except Exception:
        logging.error("변환 중 오류가 발생했습니다.\n%s", traceback.format_exc())
        sys.exit(1)
