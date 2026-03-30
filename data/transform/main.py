"""
EvenOven 파이프라인 - Main
역할: GCS raw JSONL 수집 → 정규화 → 병합 → 프랜차이즈 필터 → BQ 적재

실행 흐름:
    GCS raw_data/raw/{source}/part={PART}/dt={YYYYMMDD}/
        ↓ load_raw_files()
    place.jsonl + review.jsonl 읽기
        ↓ Normalizer (normalize_place / normalize_review)
    정규화된 레코드
        ↓ Merger (merge)
    UUID 기준 병합된 bakery + review + ai_input
        ↓ franchise_agent (run_franchise_filter)
    allowed / blocked / pending 분류
        ↓ Loader (run_loader)
    BQ bakery_snapshot / bakery_review / bakery_meta_history INSERT

PostgreSQL 적재는 AI팀 결과 이후 ai_result_loader.py에서 처리.

실행 방법:
    # 특정 날짜 전체 실행
    python main.py --dt 20260313

    # 특정 source + PART만 실행 (테스트용)
    python main.py --dt 20260313 --source naver_place --part 0

    # dry-run (GCS/BQ 실제 접근 없이 구조만 검증)
    python main.py --dt 20260313 --dry-run

환경변수 (.env):
    GCS_BUCKET          evenoven-crawler
    BQ_PROJECT          evenoven
    BQ_DATASET          ai_dataset
    VWORLD_API_KEY      (vworld geocoding)
    ANTHROPIC_API_KEY   (franchise_agent LLM)
    NAVER_CLIENT_ID     (franchise_agent 공정위 검색)
    NAVER_CLIENT_SECRET
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Optional

from dotenv import load_dotenv

# load/ 디렉토리를 sys.path에 추가 (loader.py, ai_result_loader.py)
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "load"))

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s %(message)s",
)
logger = logging.getLogger("main")

# ============================================================
# 환경변수
# ============================================================
GCS_BUCKET = os.getenv("GCS_BUCKET", "evenoven-crawler")
BQ_PROJECT = os.getenv("BQ_PROJECT", "evenoven")
BQ_DATASET = os.getenv("BQ_DATASET", "ai_dataset")
GCS_CREDENTIALS = os.getenv("GCS_CREDENTIALS_PATH", "./google.json")  # JSON 문자열 형태의 서비스 계정 키

PG_HOST     = os.getenv("PG_HOST", "localhost")
PG_PORT     = os.getenv("PG_PORT", "5432")
PG_DB       = os.getenv("PG_DB")
PG_USER     = os.getenv("PG_USER")
PG_PASSWORD = os.getenv("PG_PASSWORD")

# raw 데이터 경로 패턴
# gs://{bucket}/raw_data/raw/{source}/part={PART}/dt={YYYYMMDD}/
GCS_RAW_PREFIX = "raw_data/raw"

# 수집 대상 source 목록 (PART 0~5 분할 수집)
SOURCES = [
    "naver_place",
    "kakao_map",
    # "siksin",
]
PARTS = list(range(6))  # 0~5


# ============================================================
# 1. GCS raw 파일 목록 조회 및 읽기
# ============================================================

def list_gcs_files(
    bucket_name: str,
    prefix: str,
    storage_client=None,
) -> list[str]:
    """GCS 버킷에서 prefix 하위 JSONL 파일 목록 반환."""
    from google.cloud import storage
    client = storage_client or storage.Client()
    bucket = client.bucket(bucket_name)
    blobs  = bucket.list_blobs(prefix=prefix)
    # place.jsonl / review.jsonl 만 읽음 (search_result.jsonl 등 제외)
    TARGET_FILES = {"place.jsonl", "review.jsonl"}
    return [
        blob.name for blob in blobs
        if any(blob.name.endswith(f) for f in TARGET_FILES)
    ]


def read_jsonl_from_gcs(
    bucket_name: str,
    blob_name: str,
    storage_client=None,
) -> list[dict]:
    """GCS JSONL 파일 1개 → list[dict] 반환."""
    from google.cloud import storage
    client  = storage_client or storage.Client()
    bucket  = client.bucket(bucket_name)
    blob    = bucket.blob(blob_name)
    records = []
    with blob.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError as e:
                    logger.warning(f"JSON 파싱 실패 ({blob_name}): {e}")
    return records


def load_raw_files(
    dt: str,
    sources: Optional[list[str]] = None,
    parts: Optional[list[int]] = None,
    storage_client=None,
) -> tuple[list[tuple], list[tuple]]:
    """
    GCS에서 지정 날짜의 raw JSONL 전체 로드.

    Returns:
        place_inputs:  [(record, gcs_path), ...]   → Merger로 전달
        review_inputs: [(record, gcs_path), ...]   → Merger로 전달 (bakery_id는 Merger에서 연결)
    """
    _sources = sources or SOURCES
    _parts   = parts   or PARTS

    place_inputs:  list[tuple] = []
    review_inputs: list[tuple] = []

    for source in _sources:
        for part in _parts:
            prefix = f"{GCS_RAW_PREFIX}/{source}/part={part}/dt={dt}/"
            try:
                blob_names = list_gcs_files(GCS_BUCKET, prefix, storage_client)
            except Exception as e:
                logger.warning(f"GCS 파일 목록 조회 실패 ({prefix}): {e}")
                continue

            for blob_name in blob_names:
                try:
                    records = read_jsonl_from_gcs(GCS_BUCKET, blob_name, storage_client)
                except Exception as e:
                    logger.error(f"GCS 파일 읽기 실패 ({blob_name}): {e}")
                    continue

                gcs_path = f"gs://{GCS_BUCKET}/{blob_name}"

                # place.jsonl / review.jsonl 구분
                if "review" in blob_name:
                    for r in records:
                        review_inputs.append((r, gcs_path))
                else:
                    for r in records:
                        place_inputs.append((r, gcs_path))

    logger.info(
        f"raw 파일 로드 완료 — place: {len(place_inputs)}건 / review: {len(review_inputs)}건"
    )
    return place_inputs, review_inputs


def _load_bq_source_mapping() -> dict[tuple[str, str], str]:
    """
    BQ bakery_snapshot에서 (source_place_id, source) → bakery_id 매핑 로드.
    리뷰 전용 실행(place 없음)에서 review → bakery_id 매핑 복원용.

    우선순위:
      1. raw_data.source_ids (merger v2+: 소스별 source_place_id 전체 저장)
      2. source_place_id + source 필드 폴백 (단일 소스 또는 구버전 데이터)
    """
    from google.cloud import bigquery
    from google.oauth2 import service_account
    from merger import get_priority
    import json as _j
    try:
        creds = service_account.Credentials.from_service_account_file(GCS_CREDENTIALS)
        bq_client = bigquery.Client(project=BQ_PROJECT, credentials=creds)
        query = f"""
            SELECT id, source, source_place_id, raw_data
            FROM (
                SELECT id, source, source_place_id, raw_data,
                       ROW_NUMBER() OVER (PARTITION BY id ORDER BY snapped_at DESC) AS rn
                FROM `{BQ_PROJECT}.{BQ_DATASET}.bakery_snapshot`
            )
            WHERE rn = 1
        """
        rows = list(bq_client.query(query).result())
        mapping: dict[tuple[str, str], str] = {}
        for row in rows:
            bakery_id = row["id"]
            # 1. raw_data.source_ids (merger v2+)
            try:
                raw = _j.loads(row.get("raw_data") or "{}")
                for src, spid in raw.get("source_ids", {}).items():
                    if src and spid:
                        mapping[(spid, src)] = bakery_id
            except Exception:
                pass
            # 2. 폴백: source_place_id 필드 (단일 소스 또는 구버전)
            spid      = row.get("source_place_id")
            src_field = row.get("source") or ""
            if spid and src_field and (spid, src_field) not in mapping:
                src_list = [s.strip() for s in src_field.split(",") if s.strip()]
                if len(src_list) == 1:
                    mapping[(spid, src_list[0])] = bakery_id
                elif src_list:
                    primary = min(src_list, key=get_priority)
                    mapping[(spid, primary)] = bakery_id
        logger.info(f"BQ 매핑 로드 완료 — {len(mapping)}건")
        return mapping
    except Exception as e:
        logger.error(f"BQ 매핑 로드 실패: {e}")
        return {}


def _load_bq_review_mapping() -> dict[tuple[str, str], str]:
    """
    BQ bakery_review에서 (source_review_id, source) → bakery_id 역매핑 로드.
    source_place_id 매핑 실패 시 폴백 — 기존에 적재된 리뷰의 bakery_id 재활용.
    """
    from google.cloud import bigquery
    from google.oauth2 import service_account
    try:
        creds = service_account.Credentials.from_service_account_file(GCS_CREDENTIALS)
        bq_client = bigquery.Client(project=BQ_PROJECT, credentials=creds)
        query = f"""
            SELECT DISTINCT source_review_id, source, bakery_id
            FROM `{BQ_PROJECT}.{BQ_DATASET}.bakery_review`
            WHERE source_review_id IS NOT NULL
              AND bakery_id IS NOT NULL
        """
        rows = list(bq_client.query(query).result())
        mapping = {(r["source_review_id"], r["source"]): r["bakery_id"] for r in rows}
        logger.info(f"BQ 리뷰 역매핑 로드 완료 — {len(mapping)}건")
        return mapping
    except Exception as e:
        logger.error(f"BQ 리뷰 역매핑 로드 실패: {e}")
        return {}


def _extract_source_from_path(gcs_path: str) -> str:
    """gs://bucket/raw_data/raw/{source}/... 에서 source 추출."""
    import re
    match = re.search(r"raw/([^/]+)/part=", gcs_path)
    return match.group(1) if match else "unknown"


# ============================================================
# 3. dry-run 모드: GCS/BQ 없이 구조 검증
# ============================================================

def make_mock_inputs() -> tuple[list[tuple], list[tuple]]:
    """
    실제 GCS 없이 파이프라인 구조 검증용 mock 데이터 생성.
    수집팀 raw JSONL 포맷과 일치해야 함.
    """
    mock_gcs_place_naver  = "gs://evenoven-storage/raw_data/raw/naver_place/part=0/dt=20260313/place.jsonl"
    mock_gcs_place_kakao  = "gs://evenoven-storage/raw_data/raw/kakao_map/part=0/dt=20260313/place.jsonl"
    mock_gcs_review_naver = "gs://evenoven-storage/raw_data/raw/naver_place/part=0/dt=20260313/review.jsonl"

    place_inputs = [
        (
            {
                "name": "꾸드뱅",
                "category": "제과점영업",
                "district": "대전 유성구",
                "road_address": "대전 유성구 봉명동 641-9",
                "jibun_address": "대전 유성구 봉명동 641-9",
                "phone": "042-000-0000",
                "business_hours_raw": "매일 10:00 - 20:00",
                "kakao_rate": None,
                "naver_rate": None,
                "lat": 36.355,
                "lng": 127.345,
                "url": "https://map.naver.com/p/entry/place/123",
                "source_place_id": "naver_001",
                "월요일": "10:00 - 20:00",
            },
            mock_gcs_place_naver,
        ),
        (
            {
                "name": "꾸드뱅",
                "category": "베이커리",
                "district": "대전 유성구",
                "road_address": "대전 유성구 봉명동 641-9",
                "jibun_address": "대전 유성구 봉명동 641-9",
                "phone": None,
                "business_hours_raw": None,
                "kakao_rate": 4.5,
                "naver_rate": None,
                "lat": 36.355,
                "lng": 127.345,
                "source_place_id": "kakao_001",
            },
            mock_gcs_place_kakao,
        ),
    ]

    review_inputs = [
        (
            {
                "review_content": "에그타르트 정말 맛있어요. 소금빵도 추천합니다.",
                "score_original": 5,
                "source_place_id": "naver_001",
                "source_review_id": "rev_001",
                "visit_details": {
                    "date": "2026-03-10",
                    "day": "화요일",
                    "time_of_visit": "오전",
                    "waiting_time": "15분",
                    "purpose_1": "친구·동료",
                    "visitor_type_1": "친구·동료",
                    "reservation_status": "예약 없이 이용",
                },
            },
            mock_gcs_review_naver,
        ),
    ]

    return place_inputs, review_inputs


# ============================================================
# 4. 파이프라인 실행
# ============================================================

def run_pipeline(
    dt: str,
    sources: Optional[list[str]] = None,
    parts: Optional[list[int]] = None,
    dry_run: bool = False,
    force: bool = False,
) -> dict:
    """
    전체 파이프라인 실행.

    Args:
        dt:       수집 날짜 (YYYYMMDD)
        sources:  대상 source 목록 (None이면 전체)
        parts:    대상 PART 번호 목록 (None이면 전체 0~5)
        dry_run:  True면 GCS/BQ 실제 접근 없이 mock 데이터로 구조 검증

    Returns:
        실행 결과 요약 dict
    """
    start_time = datetime.now(timezone.utc)
    logger.info(f"파이프라인 시작 — dt={dt}, dry_run={dry_run}")

    # ── 0. 클라이언트 초기화 ──────────────────────────────────
    bq_client      = None
    storage_client = None

    if not dry_run:
        try:
            from google.cloud import bigquery, storage
            from google.oauth2 import service_account
            _creds = service_account.Credentials.from_service_account_file(GCS_CREDENTIALS)
            bq_client      = bigquery.Client(project=BQ_PROJECT, credentials=_creds)
            storage_client = storage.Client(credentials=_creds)
            logger.info("GCS / BQ 클라이언트 초기화 완료")
        except Exception as e:
            logger.error(f"클라이언트 초기화 실패: {e}")
            raise

    # ── 1. GCS raw 파일 로드 ──────────────────────────────────
    if dry_run:
        logger.info("[dry-run] mock 데이터 사용")
        place_inputs, review_inputs = make_mock_inputs()
    else:
        place_inputs, review_inputs = load_raw_files(
            dt=dt,
            sources=sources,
            parts=parts,
            storage_client=storage_client,
        )

    if not place_inputs and not review_inputs:
        logger.warning("place/review 데이터 없음 — 파이프라인 종료")
        return {"status": "skipped", "reason": "no data"}

    # ── 2. Merger: 정규화 + UUID 기준 병합 ───────────────────
    from merger import merge

    # review_inputs: [(record, gcs_path)] → [(record, source_place_id, source)]
    # merge() 내부에서 source_place_id→bakery_id 매핑을 처리하므로 한 번만 호출
    review_records = [
        (record, record.get("source_place_id") or record.get("place_id") or "", _extract_source_from_path(gcs_path))
        for record, gcs_path in review_inputs
    ]

    # place 없고 review만 있으면 BQ에서 매핑 로드 (리뷰 전용 실행)
    extra_source_mapping = None
    extra_review_mapping = None
    if not place_inputs and review_inputs:
        logger.info("place 없음 — BQ에서 source_place_id 매핑 로드 (리뷰 전용 실행)")
        extra_source_mapping = _load_bq_source_mapping()
        logger.info("place 없음 — BQ에서 source_review_id 역매핑 로드 (폴백용)")
        extra_review_mapping = _load_bq_review_mapping()

    merged_bakeries, merged_reviews, ai_input = merge(
        place_records=place_inputs,
        review_records=review_records,
        extra_source_mapping=extra_source_mapping,
        extra_review_mapping=extra_review_mapping,
    )

    logger.info(
        f"Merger 완료 — "
        f"가게: {len(merged_bakeries)}개 / "
        f"리뷰: {len(merged_reviews)}건 / "
        f"AI 입력: {len(ai_input)}개"
    )

    # ── 3. Franchise Agent: 프랜차이즈 필터링 ────────────────
    # TODO: franchise_agent 후순위 작업 — 현재 스킵, 전체 allowed 처리
    from loader import generate_batch_id
    # from franchise_agent import run_franchise_filter

    batch_id = f"batch_{dt}"

    # if dry_run:
    #     allowed, blocked, pending = merged_bakeries, [], []
    #     logger.info(f"[dry-run] 프랜차이즈 필터 스킵 — 전체 {len(allowed)}개 allowed 처리")
    # else:
    #     allowed, blocked, pending = run_franchise_filter(
    #         bakeries=merged_bakeries,
    #         batch_id=batch_id,
    #         bq_client=bq_client,
    #     )
    allowed, blocked, pending = merged_bakeries, [], []
    logger.info(f"franchise_agent 스킵 — 전체 {len(allowed)}개 allowed 처리")

    # ── 4. Loader: BQ 적재 ────────────────────────────────────
    from loader import run_loader

    if dry_run:
        # dry-run: 실제 적재 없이 결과 구조만 출력
        logger.info("[dry-run] BQ 적재 스킵 — 결과 미리보기:")
        _preview_results(merged_bakeries, merged_reviews, ai_input)
        loader_result = {
            "batch_id":        batch_id,
            "bq_snapshot":     len(merged_bakeries),
            "bq_reviews":      len(merged_reviews),
            "bq_meta_history": len(merged_bakeries),
            "pg_status":       "dry-run — 적재 없음",
            "status":          "dry-run",
        }
    else:
        loader_result = run_loader(
            allowed_bakeries=allowed,
            pending_bakeries=pending,
            reviews=merged_reviews,
            batch_id=batch_id,
            bq_client=bq_client,
            force=force,
        )

    # ── 5. 실행 요약 ──────────────────────────────────────────
    elapsed = (datetime.now(timezone.utc) - start_time).total_seconds()
    summary = {
        **loader_result,
        "dt":           dt,
        "place_raw":    len(place_inputs),
        "review_raw":   len(review_inputs),
        "merged":       len(merged_bakeries),
        "blocked":      len(blocked),
        "elapsed_sec":  round(elapsed, 1),
    }

    logger.info(f"파이프라인 완료 — {summary}")
    return summary


# ============================================================
# 5. dry-run 미리보기 헬퍼
# ============================================================

def _preview_results(
    bakeries: list[dict],
    reviews:  list[dict],
    ai_input: list[dict],
) -> None:
    """dry-run 시 결과 구조 콘솔 출력."""
    print("\n" + "=" * 60)
    print("[ 병합된 bakery 첫 번째 레코드 ]")
    if bakeries:
        preview = {k: v for k, v in bakeries[0].items() if k != "raw_data"}
        print(json.dumps(preview, ensure_ascii=False, indent=2))
        print(f"  raw_data: {bakeries[0].get('raw_data', '{}')[:80]}...")

    print("\n[ 정규화된 review 첫 번째 레코드 ]")
    if reviews:
        print(json.dumps(reviews[0], ensure_ascii=False, indent=2))

    print("\n[ AI 입력 첫 번째 레코드 ]")
    if ai_input:
        print(json.dumps(ai_input[0], ensure_ascii=False, indent=2))

    print("\n[ 요약 ]")
    print(f"  가게: {len(bakeries)}개")
    print(f"  리뷰: {len(reviews)}건")
    print(f"  float_rate 분포:")
    rates = [b.get("float_rate") for b in bakeries if b.get("float_rate") is not None]
    if rates:
        print(f"    min={min(rates):.2f} / max={max(rates):.2f} / avg={sum(rates)/len(rates):.2f}")
    else:
        print("    (별점 데이터 없음)")
    print("=" * 60 + "\n")


# ============================================================
# 6. CLI 진입점
# ============================================================

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="EvenOven 데이터 파이프라인 실행"
    )
    parser.add_argument(
        "--dt",
        required=True,
        help="수집 날짜 (YYYYMMDD). 예: 20260313",
    )
    parser.add_argument(
        "--source",
        nargs="+",
        default=None,
        help="처리할 source 목록. 예: --source naver_place kakao_map",
    )
    parser.add_argument(
        "--part",
        nargs="+",
        type=int,
        default=None,
        help="처리할 PART 번호. 예: --part 0 1",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="GCS/BQ 실제 접근 없이 mock 데이터로 구조 검증",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="이미 적재된 batch_id도 강제 재실행 (코드 수정 후 재적재 시)",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    # 날짜 형식 검증
    try:
        datetime.strptime(args.dt, "%Y%m%d")
    except ValueError:
        logger.error(f"날짜 형식 오류: {args.dt} (YYYYMMDD 형식 필요)")
        sys.exit(1)

    result = run_pipeline(
        dt=args.dt,
        sources=args.source,
        parts=args.part,
        dry_run=args.dry_run,
        force=args.force,
    )

    # 실패 시 exit code 1
    if result.get("status") not in ("success", "dry-run", "skipped"):
        sys.exit(1)
