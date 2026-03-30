"""
EvenOven 파이프라인 - Merger
역할:
  1. source별로 흩어진 raw JSONL → UUID 기준 가게 단위 통합 (bakery 레코드)
  2. 리뷰 데이터 → UUID별 묶음으로 AI팀 입력 JSONL 생성

소스별 우선순위 (필드 병합 시):
  주소:     naver_place > kakao_map > 기타
  평점:     플랫폼별 별점 5점 만점 정규화 후 평균 (PLATFORM_MAX_SCORE 기준)
  좌표:     수집 데이터 우선, 없으면 vworld API
  url/slug: naver_place 우선
"""

import json
import logging
import os
from collections import defaultdict
from typing import Optional
from normalizer import normalize_place, normalize_review, clean_address, calculate_float_rate

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# source별 신뢰도 우선순위 (낮을수록 높은 우선순위)
SOURCE_PRIORITY = {
    "naver_place":  1,
    "kakao_map":    2,
    "diningcode":   3,
    "mangoplate":   4,
    "baemin":       5,
    "yogiyo":       6,
    "coupang_eats": 7,
}


def get_priority(source: str) -> int:
    return SOURCE_PRIORITY.get(source, 99)


# ============================================================
# 1. place 레코드 병합
# ============================================================

def merge_place_records(records: list[dict]) -> dict:
    """
    동일 UUID의 여러 source place 레코드 → 하나의 bakery 레코드로 병합

    병합 전략:
    - 우선순위 높은 source의 값을 기본으로 사용
    - 각 record의 raw_data에서 source별 원본 별점을 모아 float_rate 재계산
    - float_rate = 플랫폼별 별점 5점 만점 정규화 후 단순 평균 (normalizer.PLATFORM_MAX_SCORE 기준)
    """
    if not records:
        return {}
    if len(records) == 1:
        return records[0]

    # 우선순위 정렬
    sorted_records = sorted(records, key=lambda r: get_priority(r.get("source", "")))
    base = dict(sorted_records[0])  # 가장 높은 우선순위 레코드를 기본으로

    # None 필드는 다른 소스에서 채우기
    for r in sorted_records[1:]:
        for field in ["url", "slug", "latitude", "longitude", "phone",
                      "business_hours_raw", "category"]:
            if base.get(field) is None and r.get(field) is not None:
                base[field] = r[field]

    # source별 원본 별점 수집 (각 record의 raw_data에서 파싱)
    import json as _json
    merged_raw: dict = {}
    for r in records:
        if r.get("raw_data"):
            try:
                merged_raw.update(_json.loads(r["raw_data"]))
            except Exception:
                pass

    # rate_by_source: source 식별자 → raw 별점 매핑
    # normalizer.calculate_float_rate가 PLATFORM_MAX_SCORE 기준으로 정규화
    rate_by_source: dict = {}
    for key in ("kakao_rate", "naver_rate"):
        # 향후 플랫폼 추가 시 merged_raw에 해당 키만 추가하면 자동 반영
        if merged_raw.get(key) is not None:
            # 키 이름에서 source 식별자 추출 (예: kakao_rate -> kakao)
            src_key = key.replace("_rate", "")
            rate_by_source[src_key] = merged_raw[key]

    # source_ids: 소스별 source_place_id 전체 보존 (리뷰 전용 재실행 시 매핑 복원용)
    source_ids = {}
    for r in records:
        src  = r.get("source", "")
        spid = r.get("source_place_id")
        if src and spid:
            source_ids[src] = spid
    if source_ids:
        merged_raw["source_ids"] = source_ids

    base["raw_data"]   = _json.dumps(merged_raw, ensure_ascii=False)
    base["float_rate"] = calculate_float_rate(rate_by_source)

    # source 목록 기록 (어떤 소스에서 병합됐는지 추적)
    all_sources = list({r.get("source") for r in records if r.get("source")})
    base["source"] = ",".join(sorted(all_sources))

    return base


# ============================================================
# 2. 전체 Merge 실행
# ============================================================

def merge(
    place_records: list[tuple[dict, str]],          # (record, gcs_path) 튜플 리스트
    review_records: list[tuple[dict, str, str]],    # (record, source_place_id, source) 튜플 리스트
    extra_source_mapping: dict[tuple[str, str], str] | None = None,  # BQ snapshot 폴백 매핑
    extra_review_mapping: dict[tuple[str, str], str] | None = None,  # BQ review 역매핑 폴백
) -> tuple[list[dict], list[dict], list[dict]]:
    """
    전체 Merge 실행

    Args:
        place_records:        [(raw_place_record, gcs_path), ...]
        review_records:       [(raw_review_record, source_place_id, source), ...]
                              ※ source_place_id: 수집 원본 ID, bakery_id는 내부에서 매핑
        extra_source_mapping: {(source_place_id, source): bakery_id} — BQ snapshot 폴백
        extra_review_mapping: {(source_review_id, source): bakery_id} — BQ review 역매핑 폴백

    Returns:
        (
          merged_bakeries,      # PostgreSQL bakery 테이블 적재용
          merged_reviews,       # PostgreSQL bakery_review 테이블 적재용
          ai_input_by_bakery,   # GCS ai_input 적재용 (UUID별 리뷰 묶음)
        )
    """
    import json as _j

    # 1. place 정규화 + source_place_id → bakery_id 역인덱스 구축
    normalized_places: dict[str, list[dict]] = defaultdict(list)
    source_id_to_bakery: dict[str, str] = {}   # (source_place_id, source) → bakery_id
    gcs_path_by_bakery: dict[str, str] = {}    # bakery_id → gcs_path (리뷰 collected_at용)

    for record, gcs_path in place_records:
        try:
            normalized = normalize_place(record, gcs_path)
            if normalized is None:
                continue
            bakery_id = normalized["id"]
            normalized_places[bakery_id].append(normalized)

            # 모든 source에서 온 source_place_id를 bakery_id에 매핑
            spid   = record.get("source_place_id")
            source = record.get("source", "")
            if spid:
                source_id_to_bakery[(spid, source)] = bakery_id
            gcs_path_by_bakery[bakery_id] = gcs_path
        except Exception as e:
            logger.error(f"place 정규화 실패 ({record.get('name')}): {e}")

    # 2. UUID별 병합
    merged_bakeries = []
    for bakery_id, records in normalized_places.items():
        merged = merge_place_records(records)
        merged_bakeries.append(merged)

    logger.info(f"place 병합 완료: {len(merged_bakeries)}개 가게")

    # place 없을 때 PG 매핑으로 보완 (리뷰 전용 실행)
    if extra_source_mapping:
        for k, v in extra_source_mapping.items():
            if k not in source_id_to_bakery:
                source_id_to_bakery[k] = v
        logger.info(f"PG 폴백 매핑 적용 — {len(extra_source_mapping)}건")

    # 3. review 정규화
    merged_reviews: dict[str, dict] = {}  # review_id → review (동일 UUID 중복 dedup)
    ai_reviews_by_bakery: dict[str, list[dict]] = defaultdict(list)
    unmapped = 0
    review_fallback_hit = 0
    _warned_spids: set = set()  # 매핑 실패 source_place_id — 중복 경고 방지

    for record, source_place_id, source in review_records:
        # 1차: source_place_id + source 조합으로 bakery_id 매핑
        bakery_id = source_id_to_bakery.get((source_place_id, source))

        # 2차 폴백: BQ bakery_review의 source_review_id → bakery_id 역매핑
        if not bakery_id and extra_review_mapping:
            source_review_id = record.get("source_review_id") or record.get("id") or ""
            if source_review_id:
                bakery_id = extra_review_mapping.get((source_review_id, source))
                if bakery_id:
                    review_fallback_hit += 1

        if not bakery_id:
            if (source_place_id, source) not in _warned_spids:
                logger.warning(f"bakery_id 매핑 실패 (place 필터링됨): source_place_id={source_place_id}, source={source}")
                _warned_spids.add((source_place_id, source))
            unmapped += 1
            continue

        try:
            gcs_path = gcs_path_by_bakery.get(bakery_id)
            normalized = normalize_review(record, bakery_id, source, gcs_path)
            if normalized is None:
                continue  # 카카오 블로그 리뷰 등 필터링됨

            if normalized["id"] in merged_reviews:
                logger.debug(f"리뷰 중복 dedup: {normalized['id']}")
            merged_reviews[normalized["id"]] = normalized

            # AI팀 입력용: 소스별 원본 필드 보존
            content = record.get("review_content") or record.get("review_text")
            score   = record.get("score_original") if record.get("score_original") is not None else record.get("review_score")
            ai_reviews_by_bakery[bakery_id].append({
                "source":         source,
                "review_content": content,
                "score_original": score,
                "visit_details":  record.get("visit_details"),
            })
        except Exception as e:
            logger.error(f"review 정규화 실패: {e}")

    if review_fallback_hit:
        logger.info(f"review 역매핑 폴백 적용 — {review_fallback_hit}건")
    if unmapped:
        logger.warning(f"bakery_id 매핑 실패 리뷰 총 {unmapped}건 드롭")
    merged_reviews_list = list(merged_reviews.values())
    logger.info(f"review 정규화 완료: {len(merged_reviews_list)}건")

    # 4. AI팀 입력 JSONL 생성 (UUID별 리뷰 묶음)
    ai_input_by_bakery = []
    bakery_name_map = {b["id"]: b["name"] for b in merged_bakeries}
    bakery_raw_map  = {b["id"]: b for b in merged_bakeries}

    for bakery_id, reviews in ai_reviews_by_bakery.items():
        bakery  = bakery_raw_map.get(bakery_id, {})
        raw     = _j.loads(bakery.get("raw_data") or "{}")
        ai_input_by_bakery.append({
            "bakery_id":       bakery_id,
            "place_name":      bakery_name_map.get(bakery_id, ""),
            "review_keywords": raw.get("review_keywords", []),
            "reviews":         reviews,
        })

    logger.info(f"AI 입력 생성 완료: {len(ai_input_by_bakery)}개 가게")

    return merged_bakeries, merged_reviews_list, ai_input_by_bakery


# ============================================================
# 동작 확인용 샘플 실행
# ============================================================

if __name__ == "__main__":
    # 같은 가게가 naver_place, kakao_map 두 소스에서 수집된 상황 시뮬레이션
    # naver_place: 텍스트 리뷰/대기시간 O, 별점 X (서비스 종료)
    naver_record = {
        "name": "꾸드뱅",
        "category": "제과점영업",
        "district": "대전 유성구",
        "road_address": "대전 유성구 봉명동 641-9복사",
        "jibun_address": "대전 유성구 봉명동 641-9복사",
        "phone": "042-000-0000",
        "business_hours_raw": "매일 10:00 - 20:00",
        "kakao_rate": None,   # 네이버 별점 없음
        "naver_rate": None,   # 네이버 별점 서비스 종료
        "lat": 36.355,
        "lng": 127.345,
        "url": "https://map.naver.com/p/entry/place/123",
        "waiting": None,
        "keyword": None,
        "source": "naver_place",
        "source_place_id": "naver_001",
        "collected_at": "2026-03-05T00:00:00+00:00",
        "raw": {},
        "월요일": "10:00 - 20:00",
    }

    # kakao_map: 별점 O (5점 만점) — 현재 유일하게 안정적 수집
    kakao_record = {
        "name": "꾸드뱅",
        "category": "베이커리",
        "district": "대전 유성구",
        "road_address": "대전 유성구 봉명동 641-9",
        "jibun_address": "대전 유성구 봉명동 641-9",
        "phone": None,
        "business_hours_raw": None,
        "kakao_rate": 4.5,    # 카카오맵 별점
        "naver_rate": None,
        "lat": 36.355,
        "lng": 127.345,
        "url": None,
        "waiting": None,
        "keyword": None,
        "source": "kakao_map",
        "source_place_id": "kakao_001",
        "collected_at": "2026-03-05T00:00:00+00:00",
        "raw": {},
    }

    sample_review = {
        "review_content": "에그타르트 먹으러 갔는데 품절이슈.. 크림브륄레 맛있었어요",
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

    gcs_naver = "raw_data/raw/naver_place/part=0/dt=20260305/place.jsonl"
    gcs_kakao = "raw_data/raw/kakao_map/part=0/dt=20260305/place.jsonl"

    bakeries, reviews, ai_input = merge(
        place_records=[
            (naver_record, gcs_naver),
            (kakao_record, gcs_kakao),
        ],
        review_records=[
            (sample_review, "naver_001", "naver_place"),
        ],
    )

    print("=== 병합된 bakery ===")
    print(json.dumps(bakeries[0], ensure_ascii=False, indent=2))
    print(f"\n=== 병합 결과 ===")
    print(f"float_rate:  {bakeries[0]['float_rate']}")
    print(f"raw_data:    {bakeries[0].get('raw_data', '')[:80]}")
    print(f"source:      {bakeries[0]['source']}")
    print(f"\n=== AI 입력 JSONL (가게 1개) ===")
    print(json.dumps(ai_input[0], ensure_ascii=False, indent=2))
