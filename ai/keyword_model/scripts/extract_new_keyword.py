# scripts/extract_new_keyword.py
# -*- coding: utf-8 -*-

import os
import re
import sys
import html
import json
import time
import logging
import requests
import datetime
from pathlib import Path
from typing import List, Dict, Any, Set, Tuple
from dotenv import load_dotenv

load_dotenv()

# -----------------------------
# stdout / stderr UTF-8 강제
# -----------------------------
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# -----------------------------
# 설정
# -----------------------------
NAVER_CLIENT_ID = os.getenv("NAVER_CLIENT_ID")
NAVER_CLIENT_SECRET = os.getenv("NAVER_CLIENT_SECRET")
GMS_KEY = os.getenv("GMS_KEY")

BASE_JSON_PATH = os.getenv("BASE_JSON_PATH", "base_keywords.json")
NEW_KEYWORD_OUTPUT_PATH = os.getenv("NEW_KEYWORD_OUTPUT_PATH", "new_keyword.json")

BLOG_API_URL = "https://openapi.naver.com/v1/search/blog.json"
TREND_API_URL = "https://openapi.naver.com/v1/datalab/search"
GEMINI_URL = (
    "https://gms.ssafy.io/gmsapi/generativelanguage.googleapis.com/"
    f"v1beta/models/gemini-2.5-flash-lite:generateContent?key={GMS_KEY}"
)

DISCOVERY_QUERIES = ["요즘 유행 빵", "SNS 인기 디저트"]
TREND_THRESHOLD = 50

TARGET_CATEGORIES = ["menu", "taste", "texture", "topping", "store"]


# -----------------------------
# 로거
# -----------------------------
def setup_logger() -> logging.Logger:
    logger = logging.getLogger("extract_new_keyword")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    log_dir = Path("artifacts/logs")
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "extract_new_keyword.log"

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    return logger


logger = setup_logger()


# -----------------------------
# 공용 유틸
# -----------------------------
def normalize_text(text: str) -> str:
    return " ".join(str(text).strip().split())


def safe_print(message: str, level: str = "info") -> None:
    safe_text = str(message).encode("utf-8", errors="replace").decode("utf-8", errors="replace")
    if level == "warning":
        logger.warning(safe_text)
    elif level == "error":
        logger.error(safe_text)
    else:
        logger.info(safe_text)


def unique_keep_order(items: List[str]) -> List[str]:
    seen = set()
    result = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def validate_required_env() -> None:
    missing = []
    if not NAVER_CLIENT_ID:
        missing.append("NAVER_CLIENT_ID")
    if not NAVER_CLIENT_SECRET:
        missing.append("NAVER_CLIENT_SECRET")
    if not GMS_KEY:
        missing.append("GMS_KEY")

    if missing:
        raise EnvironmentError(f"필수 환경변수가 없습니다: {', '.join(missing)}")


def clean_text(text: str) -> str:
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[^0-9A-Za-z가-힣\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def safe_json_loads(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # 코드블록 제거 시도
        cleaned = text.strip()
        cleaned = re.sub(r"^```json\s*", "", cleaned)
        cleaned = re.sub(r"^```\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        return json.loads(cleaned)


def empty_result_json() -> Dict[str, List[str]]:
    return {key: [] for key in TARGET_CATEGORIES}


# -----------------------------
# 0. Base Keywords 로드
# -----------------------------
def load_base_keywords(path: str) -> Tuple[Dict[str, Any], Set[str]]:
    try:
        base_path = Path(path)
        if base_path.exists():
            with base_path.open("r", encoding="utf-8") as f:
                base_data = json.load(f)

            all_set: Set[str] = set()
            for key in TARGET_CATEGORIES:
                values = base_data.get(key, [])
                if isinstance(values, list):
                    all_set.update(normalize_text(v) for v in values if normalize_text(v))

            safe_print(f"[설정] {path} 로드 완료 (기존 키워드 {len(all_set)}개 발견)")
            return base_data, all_set

        safe_print(f"[경고] {path} 파일이 없습니다. 빈 리스트로 시작합니다.", level="warning")
        return {}, set()

    except Exception as e:
        safe_print(f"[오류] base keywords 파일 읽기 중 에러 발생: {e}", level="error")
        return {}, set()


# -----------------------------
# 1. 블로그 데이터 수집
# -----------------------------
def collect_blog_data() -> List[str]:
    safe_print("")
    safe_print("[Step 1] 네이버 블로그 데이터 수집 시작...")

    headers = {
        "X-Naver-Client-Id": NAVER_CLIENT_ID,
        "X-Naver-Client-Secret": NAVER_CLIENT_SECRET,
    }

    collected_texts: List[str] = []

    for query in DISCOVERY_QUERIES:
        try:
            safe_print(f"  - 검색어: {query}")
            response = requests.get(
                BLOG_API_URL,
                headers=headers,
                params={"query": query, "display": 50},
                timeout=15,
            )
            response.raise_for_status()

            items = response.json().get("items", [])
            for item in items:
                title = clean_text(item.get("title", ""))
                description = clean_text(item.get("description", ""))
                merged = normalize_text(f"{title} {description}")
                if merged:
                    collected_texts.append(merged)

            safe_print(f"    수집 건수: {len(items)}")

        except requests.RequestException as e:
            safe_print(f"  ! 네이버 블로그 수집 오류 ({query}): {e}", level="warning")
        except Exception as e:
            safe_print(f"  ! 예기치 않은 수집 오류 ({query}): {e}", level="warning")

    collected_texts = unique_keep_order(collected_texts)
    safe_print(f"[Step 1 완료] 최종 수집 텍스트 수: {len(collected_texts)}")
    return collected_texts


# -----------------------------
# 2. Gemini 키워드 추출
# -----------------------------
def extract_with_gemini_chunked(all_texts: List[str], base_set: Set[str]) -> Dict[str, Any]:
    safe_print("")
    safe_print("[Step 2] Gemini AI 키워드 분석 및 신규 후보 추출...")

    final_result = empty_result_json()

    exclude_sample = ", ".join(list(base_set)[:50]) if base_set else "예시 없음"
    chunk_size = 25
    total_chunks = (len(all_texts) + chunk_size - 1) // chunk_size

    for i in range(0, len(all_texts), chunk_size):
        chunk_index = i // chunk_size + 1
        chunk = all_texts[i:i + chunk_size]
        combined_chunk = "\n".join(chunk)

        prompt = f"""
베이커리 트렌드 분석가로서 아래 텍스트에서 '새로운' 키워드를 추출하세요.

[제외 대상]
{exclude_sample}
위 예시처럼 이미 널리 알려진 기존 키워드는 포함하지 마세요.

[분류 기준]
- menu: '크루키', '두바이소금빵' 같은 구체적인 메뉴명
- store: '아늑한', '주차가능', '사진잘나옴' 등 매장 특징
- store에는 매장명과 지역명이 들어가면 안 됩니다.
- taste: 빵의 맛 관련 키워드
- texture: 빵의 식감 관련 키워드
- topping: 크림, 과일 등 토핑 종류

[출력 형식]
반드시 아래 JSON 형식만 출력하세요.
{{
  "menu": [],
  "taste": [],
  "texture": [],
  "topping": [],
  "store": []
}}

텍스트:
{combined_chunk}
""".strip()

        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"response_mime_type": "application/json"},
        }

        try:
            response = requests.post(
                GEMINI_URL,
                headers={"Content-Type": "application/json"},
                json=payload,
                timeout=60,
            )
            response.raise_for_status()

            response_json = response.json()
            candidates = response_json.get("candidates", [])
            if not candidates:
                safe_print(f"  - ({chunk_index}/{total_chunks}) Gemini 응답 candidates 없음", level="warning")
                continue

            text = candidates[0]["content"]["parts"][0]["text"]
            chunk_json = safe_json_loads(text)

            if isinstance(chunk_json, list) and chunk_json:
                chunk_json = chunk_json[0]

            if not isinstance(chunk_json, dict):
                safe_print(f"  - ({chunk_index}/{total_chunks}) Gemini 응답이 dict 형식이 아님", level="warning")
                continue

            for key in TARGET_CATEGORIES:
                values = chunk_json.get(key, [])
                if not isinstance(values, list):
                    continue

                normalized_values = []
                for item in values:
                    item_str = normalize_text(str(item))
                    if item_str and item_str not in base_set:
                        normalized_values.append(item_str)

                final_result[key].extend(normalized_values)

            safe_print(f"  - ({chunk_index}/{total_chunks}) Gemini 분석 완료")
            time.sleep(1)

        except requests.RequestException as e:
            safe_print(f"  - ({chunk_index}/{total_chunks}) Gemini 요청 오류: {e}", level="warning")
            continue
        except Exception as e:
            safe_print(f"  - ({chunk_index}/{total_chunks}) Gemini 파싱 오류: {e}", level="warning")
            continue

    for key in TARGET_CATEGORIES:
        cleaned = [normalize_text(str(item)) for item in final_result[key] if normalize_text(str(item))]
        final_result[key] = unique_keep_order(cleaned)

    safe_print(
        "[Step 2 완료] "
        + ", ".join(f"{k}={len(final_result.get(k, []))}" for k in TARGET_CATEGORIES)
    )
    return final_result


# -----------------------------
# 3. 네이버 트렌드 검증
# -----------------------------
def filter_by_trend(extracted_json: Dict[str, Any], base_set: Set[str]) -> Dict[str, Any]:
    stop_words = ["빵", "케이크", "디저트", "맛집", "카페", "베이커리", "추천"]
    menu_keywords = [
        m for m in extracted_json.get("menu", [])
        if len(m) > 1 and m not in stop_words and m not in base_set
    ]

    safe_print("")
    safe_print(f"[Step 3] 트렌드 검증 시작 (대상 menu: {len(menu_keywords)}개)")

    headers = {
        "X-Naver-Client-Id": NAVER_CLIENT_ID,
        "X-Naver-Client-Secret": NAVER_CLIENT_SECRET,
        "Content-Type": "application/json",
    }

    end_date = datetime.date.today().strftime("%Y-%m-%d")
    start_date = (datetime.date.today() - datetime.timedelta(days=7)).strftime("%Y-%m-%d")
    valid_menu: List[str] = []

    for i in range(0, len(menu_keywords), 5):
        chunk = menu_keywords[i:i + 5]
        body = {
            "startDate": start_date,
            "endDate": end_date,
            "timeUnit": "week",
            "keywordGroups": [{"groupName": kw, "keywords": [kw]} for kw in chunk],
        }

        success = False
        for retry in range(3):
            try:
                response = requests.post(
                    TREND_API_URL,
                    headers=headers,
                    json=body,
                    timeout=15,
                )
                response.raise_for_status()

                results = response.json().get("results", [])
                for item in results:
                    data = item.get("data", [])
                    score = data[-1]["ratio"] if data else 0
                    if score >= TREND_THRESHOLD:
                        safe_print(f"    [PASS] {item['title']} ({score:.2f})")
                        valid_menu.append(item["title"])

                success = True
                break

            except requests.RequestException as e:
                safe_print(
                    f"    [RETRY {retry + 1}/3] 트렌드 API 오류 ({', '.join(chunk)}): {e}",
                    level="warning",
                )
                time.sleep(1 if retry < 2 else 2)
            except Exception as e:
                safe_print(
                    f"    [RETRY {retry + 1}/3] 트렌드 파싱 오류 ({', '.join(chunk)}): {e}",
                    level="warning",
                )
                time.sleep(1 if retry < 2 else 2)

        if not success:
            safe_print(f"    [SKIP] 트렌드 검증 실패 chunk: {', '.join(chunk)}", level="warning")

        time.sleep(0.5)

    extracted_json["menu"] = unique_keep_order(valid_menu)

    final_all: List[str] = []
    for key in TARGET_CATEGORIES:
        final_all.extend(extracted_json.get(key, []))

    extracted_json["all_keywords"] = unique_keep_order([kw for kw in final_all if kw not in base_set])

    safe_print(
        "[Step 3 완료] "
        + ", ".join(f"{k}={len(extracted_json.get(k, []))}" for k in TARGET_CATEGORIES)
        + f", all_keywords={len(extracted_json.get('all_keywords', []))}"
    )
    return extracted_json


# -----------------------------
# 메인 실행부
# -----------------------------
def main() -> None:
    started_at = time.time()
    safe_print("===== extract_new_keyword 시작 =====")

    try:
        validate_required_env()

        base_data, base_set = load_base_keywords(BASE_JSON_PATH)
        _ = base_data  # 현재는 count/reference 목적

        raw_texts = collect_blog_data()
        if not raw_texts:
            safe_print("[중단] 수집된 블로그 텍스트가 없어 new_keyword.json 생성을 건너뜁니다.", level="warning")
            final_json = empty_result_json()
            final_json["all_keywords"] = []
            with open(NEW_KEYWORD_OUTPUT_PATH, "w", encoding="utf-8") as f:
                json.dump(final_json, f, ensure_ascii=False, indent=2)
            return

        result_json = extract_with_gemini_chunked(raw_texts, base_set)
        final_json = filter_by_trend(result_json, base_set)

        output_path = Path(NEW_KEYWORD_OUTPUT_PATH)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as f:
            json.dump(final_json, f, ensure_ascii=False, indent=2)

        elapsed = round(time.time() - started_at, 2)
        safe_print(f"[완료] 신규 키워드 분석 결과가 '{NEW_KEYWORD_OUTPUT_PATH}'에 저장되었습니다.")
        safe_print(f"[완료] 총 소요 시간: {elapsed}초")
        safe_print("===== extract_new_keyword 종료 =====")

    except Exception as e:
        safe_print(f"[실패] extract_new_keyword 실행 중 오류: {e}", level="error")
        raise


if __name__ == "__main__":
    main()