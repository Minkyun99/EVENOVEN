"""
EvenOven 파이프라인 - Loader v2
역할:
  PostgreSQL은 건드리지 않음 (AI 결과 나올 때까지 적재 보류)
  A. BQ bakery_snapshot INSERT     ← PostgreSQL 롤백용 전체 스냅샷
  B. BQ bakery_review INSERT       ← AI 학습용 리뷰 원문
  C. BQ bakery_meta_history INSERT ← AI 조인용 메타 (PostgreSQL 대체)

변경이력:
  v1: PostgreSQL UPSERT + BQ INSERT 혼합
  v2: PostgreSQL 적재 제거 (ai_result_loader로 이관)
      bakery_meta → bakery_meta_history 테이블명 변경
      bakery_snapshot INSERT 추가
      pipeline_change_log 제거 (BQ snapshot으로 대체)
      reservation_status 필드 추가 (실제 수집 데이터 반영)

파이프라인 위치:
  Merger → franchise_agent → [Loader] → (대기) → ai_result_loader
"""

import os
import json
import logging
import time
from datetime import datetime, timezone, date as _date, timedelta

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
BQ_PROJECT       = os.getenv("BQ_PROJECT", "evenoven")
BQ_DATASET       = os.getenv("BQ_DATASET", "evenoven_dataset")
PIPELINE_VERSION = os.getenv("PIPELINE_VERSION", "v1.0.0")

PG_HOST          = os.getenv("PG_HOST")
PG_PORT          = os.getenv("PG_PORT", "5432")
PG_DB            = os.getenv("PG_DB")
PG_USER          = os.getenv("PG_USER")
PG_PASSWORD      = os.getenv("PG_PASSWORD")


# ============================================================
# 배치 ID
# ============================================================

def generate_batch_id() -> str:
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"batch_{today}"


# ============================================================
# BQ 클라이언트
# ============================================================

def get_bq_client():
    from google.cloud import bigquery
    return bigquery.Client(project=BQ_PROJECT)


def get_pg_connection():
    import psycopg2
    return psycopg2.connect(
        host=PG_HOST, port=PG_PORT,
        dbname=PG_DB, user=PG_USER, password=PG_PASSWORD,
    )


# ============================================================
# PostgreSQL 가게 INSERT
# 메타 + float_rate만. text_rate / raw_data(AI 결과)는 ai_result_loader 담당.
# ============================================================

_BAKERIES_INSERT_SQL = """
INSERT INTO bakeries (
    id, name, category, district, road_address, jibun_address, phone,
    url, slug, latitude, longitude,
    business_hours_raw, monday, tuesday, wednesday, thursday,
    friday, saturday, sunday,
    float_rate, raw_data, rating,
    created_at, updated_at
) VALUES (
    %(id)s, %(name)s, %(category)s, %(district)s, %(road_address)s,
    %(jibun_address)s, %(phone)s,
    %(url)s, %(slug)s, %(latitude)s, %(longitude)s,
    %(business_hours_raw)s, %(monday)s, %(tuesday)s, %(wednesday)s,
    %(thursday)s, %(friday)s, %(saturday)s, %(sunday)s,
    %(float_rate)s, '{}', 0.0,
    %(now)s, %(now)s
)
ON CONFLICT (id) DO UPDATE SET
    name               = EXCLUDED.name,
    category           = EXCLUDED.category,
    road_address       = EXCLUDED.road_address,
    jibun_address      = COALESCE(EXCLUDED.jibun_address,      bakeries.jibun_address),
    phone              = COALESCE(EXCLUDED.phone,              bakeries.phone),
    url                = COALESCE(EXCLUDED.url,                bakeries.url),
    slug               = COALESCE(EXCLUDED.slug,               bakeries.slug),
    latitude           = COALESCE(EXCLUDED.latitude,           bakeries.latitude),
    longitude          = COALESCE(EXCLUDED.longitude,          bakeries.longitude),
    business_hours_raw = COALESCE(EXCLUDED.business_hours_raw, bakeries.business_hours_raw),
    monday             = COALESCE(EXCLUDED.monday,             bakeries.monday),
    tuesday            = COALESCE(EXCLUDED.tuesday,            bakeries.tuesday),
    wednesday          = COALESCE(EXCLUDED.wednesday,          bakeries.wednesday),
    thursday           = COALESCE(EXCLUDED.thursday,           bakeries.thursday),
    friday             = COALESCE(EXCLUDED.friday,             bakeries.friday),
    saturday           = COALESCE(EXCLUDED.saturday,           bakeries.saturday),
    sunday             = COALESCE(EXCLUDED.sunday,             bakeries.sunday),
    float_rate         = EXCLUDED.float_rate,
    updated_at         = EXCLUDED.updated_at
    -- text_rate, raw_data(AI 결과)는 ai_result_loader 담당 → 건드리지 않음
RETURNING id, xmax
"""


def insert_bakeries_to_postgres(bakeries: list[dict], pg_conn) -> tuple[int, int]:
    """
    가게 메타 + float_rate → PostgreSQL INSERT/UPDATE.
    - 신규 가게: row 생성 (text_rate=NULL, raw_data='{}')
    - 기존 가게: 메타 갱신 (text_rate/raw_data AI 결과는 건드리지 않음)
    - lat/lng 없는 가게는 스킵 (PostgreSQL NOT NULL 제약)
    """
    now = datetime.now(timezone.utc).isoformat()
    inserted = updated = skipped = 0

    with pg_conn.cursor() as cur:
        for b in bakeries:
            if b.get("latitude") is None or b.get("longitude") is None:
                skipped += 1
                continue
            row = dict(b)
            row["now"] = now
            cur.execute(_BAKERIES_INSERT_SQL, row)
            result = cur.fetchone()
            if result and result[1] == 0:
                inserted += 1
            else:
                updated += 1

    pg_conn.commit()
    if skipped:
        logger.warning(f"lat/lng 없는 가게 {skipped}건 → PostgreSQL 스킵")
    logger.info(f"PostgreSQL 가게 적재 완료 — INSERT: {inserted} / UPDATE: {updated}")
    return inserted, updated


def _batch_already_loaded(bq_client, batch_id: str) -> bool:
    """BQ bakery_review에 동일 batch_id가 이미 있으면 True (중복 실행 방지)."""
    from google.cloud import bigquery
    table = f"{BQ_PROJECT}.{BQ_DATASET}.bakery_review"
    query = f"SELECT COUNT(*) AS cnt FROM `{table}` WHERE batch_id = @batch_id"
    job_config = bigquery.QueryJobConfig(
        query_parameters=[bigquery.ScalarQueryParameter("batch_id", "STRING", batch_id)]
    )
    rows = list(bq_client.query(query, job_config=job_config))
    return rows[0].cnt > 0


def _insert_rows(bq_client, table_id: str, rows: list[dict], label: str,
                 chunk_size: int = 1000, max_retries: int = 3) -> int:
    """
    BQ INSERT 공통 헬퍼 — chunk_size 단위로 분할 전송.
    실패한 청크는 exponential backoff로 max_retries회 재시도.
    모든 재시도 소진 시 RuntimeError (파이프라인 전체 재실행 필요).

    각 row에 "_insert_id" 키가 있으면 insertId로 사용 (재시도 시 중복 방지).
    "_insert_id"는 BQ 테이블에 저장되지 않는 API 메타데이터.

    BQ Streaming Insert 제한: 요청당 최대 10,000행 / 10MB
    """
    if not rows:
        return 0
    total_chunks = -(-len(rows) // chunk_size)  # ceiling div
    for i in range(0, len(rows), chunk_size):
        chunk = rows[i:i + chunk_size]
        chunk_label = f"{label} chunk {i // chunk_size + 1}/{total_chunks}"

        # row_ids: Python BQ 클라이언트의 insertId 전달 방식 (REST API의 {"insertId","json"} 포맷과 다름)
        if "_insert_id" in chunk[0]:
            row_ids = [r.pop("_insert_id") for r in chunk]
        else:
            row_ids = None

        for attempt in range(1, max_retries + 1):
            errors = bq_client.insert_rows_json(table_id, chunk, row_ids=row_ids)
            if not errors:
                break

            # 'stopped'는 앞선 오류의 cascade — 실제 원인 오류만 추출
            root_errors = [e for e in errors if any(
                err.get("reason") != "stopped" for err in e.get("errors", [])
            )]
            log_errors = root_errors if root_errors else errors[:3]

            wait = 2 ** attempt  # 2s, 4s, 8s
            logger.warning(
                f"BQ {chunk_label} insert 실패 (시도 {attempt}/{max_retries}, "
                f"root {len(root_errors)}건 / 전체 {len(errors)}건), "
                f"{wait}초 후 재시도: {log_errors}"
            )
            if attempt == max_retries:
                logger.error(f"BQ {chunk_label} insert 최종 실패 — 행 {i}~{i + len(chunk)}")
                raise RuntimeError(f"BQ {label} insert 실패 (chunk {i}~{i + len(chunk)}): {log_errors}")
            time.sleep(wait)

    logger.info(f"BQ {label} INSERT 완료 — {len(rows)}건")
    return len(rows)


# ============================================================
# A. bakery_snapshot INSERT
# PostgreSQL UPSERT 전 전체 스냅샷 → 롤백 기준
# ============================================================

def insert_bakery_snapshot(
    bakeries: list[dict],
    batch_id: str,
    bq_client,
) -> int:
    table_id = f"{BQ_PROJECT}.{BQ_DATASET}.bakery_snapshot"
    now      = datetime.now(timezone.utc).isoformat()

    rows = [{
        "_insert_id":         f"{batch_id}_{b.get('id')}",  # 재시도 중복 방지
        # bakeries 컬럼 전체
        "id":                 b.get("id"),
        "name":               b.get("name"),
        "category":           b.get("category"),
        "district":           b.get("district"),
        "road_address":       b.get("road_address"),
        "jibun_address":      b.get("jibun_address"),
        "phone":              b.get("phone"),
        "url":                b.get("url"),
        "slug":               b.get("slug"),
        "latitude":           b.get("latitude"),
        "longitude":          b.get("longitude"),
        "business_hours_raw": b.get("business_hours_raw"),
        "monday":             b.get("monday"),
        "tuesday":            b.get("tuesday"),
        "wednesday":          b.get("wednesday"),
        "thursday":           b.get("thursday"),
        "friday":             b.get("friday"),
        "saturday":           b.get("saturday"),
        "sunday":             b.get("sunday"),
        "float_rate":         b.get("float_rate"),
        # text_rate는 AI 결과 전이라 NULL
        "text_rate":          None,
        # raw_data: kakao_rate/naver_rate 포함 초기값
        "raw_data":           b.get("raw_data", "{}"),
        "source":             b.get("source"),
        "source_place_id":    b.get("source_place_id"),
        "collected_at":       b.get("collected_at"),
        # 스냅샷 메타
        "batch_id":           batch_id,
        "snapped_at":         now,
    } for b in bakeries]

    return _insert_rows(bq_client, table_id, rows, "bakery_snapshot")


_BQ_DATE_MIN = (_date.today() - timedelta(days=3650)).isoformat()
_BQ_DATE_MAX = (_date.today() + timedelta(days=366)).isoformat()


def _safe_visit_date(val) -> str | None:
    """BQ 스트리밍 파티션 허용 범위(최근 10년~내년) 벗어난 날짜는 None 처리."""
    if not val or not isinstance(val, str):
        return None
    try:
        datetime.strptime(val, "%Y-%m-%d")
    except ValueError:
        return None
    return val if _BQ_DATE_MIN <= val <= _BQ_DATE_MAX else None


# ============================================================
# B. bakery_review INSERT
# AI 학습용 리뷰 원문 (실제 수집 데이터 기준)
# ============================================================

def insert_reviews(
    reviews: list[dict],
    batch_id: str,
    bq_client,
) -> int:
    table_id = f"{BQ_PROJECT}.{BQ_DATASET}.bakery_review"
    now      = datetime.now(timezone.utc).isoformat()

    rows = [{
        "_insert_id":         r.get("id"),  # review id는 전역 고유 — 재시도 중복 방지
        "id":                 r.get("id"),
        "bakery_id":          r.get("bakery_id"),
        "source":             r.get("source"),           # 수집 출처
        "content":            r.get("content"),          # review_content
        "score":              r.get("score"),            # score_original
        # visit_details 하위 필드
        "visit_date":         _safe_visit_date(r.get("visit_date")),
        "visit_day":          r.get("visit_day"),
        "time_of_visit":      r.get("time_of_visit"),
        "reservation_status": r.get("reservation_status"),
        "waiting_time":       r.get("waiting_time"),
        "purpose":            r.get("purpose"),          # purpose_1
        "visitor_type":       r.get("visitor_type"),     # visitor_type_1
        # 수집 메타
        "source_review_id":   r.get("source_review_id"),
        "collected_at":       r.get("collected_at"),
        "batch_id":           batch_id,
        "loaded_at":          now,
    } for r in reviews]

    return _insert_rows(bq_client, table_id, rows, "bakery_review")


# ============================================================
# C. bakery_meta_history INSERT
# AI 조인용 가게 기본정보 (PostgreSQL 적재 전이라 BQ가 유일한 메타 소스)
# ============================================================

def insert_bakery_meta_history(
    bakeries: list[dict],
    batch_id: str,
    bq_client,
) -> int:
    table_id = f"{BQ_PROJECT}.{BQ_DATASET}.bakery_meta_history"
    now      = datetime.now(timezone.utc).isoformat()

    rows = [{
        "_insert_id":   f"{batch_id}_{b.get('id')}",  # 재시도 중복 방지
        "id":           b.get("id"),
        "name":         b.get("name"),
        "category":     b.get("category"),
        "district":     b.get("district"),
        "road_address": b.get("road_address"),
        "phone":        b.get("phone"),
        "slug":         b.get("slug"),
        "float_rate":   b.get("float_rate"),
        # raw_data에 kakao_rate/naver_rate 포함
        "raw_data":     b.get("raw_data", "{}"),
        "collected_at": b.get("collected_at"),
        "batch_id":     batch_id,
        "loaded_at":    now,
    } for b in bakeries]

    return _insert_rows(bq_client, table_id, rows, "bakery_meta_history")


# ============================================================
# 메인 실행
# ============================================================

def run_loader(
    allowed_bakeries: list[dict],
    pending_bakeries: list[dict],
    reviews: list[dict],
    batch_id: str = None,
    bq_client=None,
    pg_conn=None,
    force: bool = False,
) -> dict:
    """
    Loader 메인 실행

    Args:
        allowed_bakeries: franchise_agent white 판정 가게
        pending_bakeries: franchise_agent pending 판정 가게
                          (BQ에는 적재, PostgreSQL은 ai_result_loader에서 처리)
        reviews:          정규화된 리뷰 전체
        batch_id:         실행 배치 ID (없으면 자동 생성). franchise_agent와 동일값 사용 필요.
        bq_client:        BigQuery 클라이언트

    Returns:
        실행 결과 요약 dict
    """
    batch_id   = batch_id or generate_batch_id()
    _bq_client = bq_client or get_bq_client()
    _pg_conn   = pg_conn   or get_pg_connection()

    if _batch_already_loaded(_bq_client, batch_id):
        if force:
            logger.warning(
                f"batch_id={batch_id} 이미 존재하지만 force=True — 재실행합니다. "
                f"중복 방지를 위해 BQ에서 해당 batch_id 행을 먼저 삭제하세요:\n"
                f"  DELETE FROM `{BQ_PROJECT}.{BQ_DATASET}.bakery_review`       WHERE batch_id='{batch_id}';\n"
                f"  DELETE FROM `{BQ_PROJECT}.{BQ_DATASET}.bakery_meta_history` WHERE batch_id='{batch_id}';\n"
                f"  DELETE FROM `{BQ_PROJECT}.{BQ_DATASET}.bakery_snapshot`     WHERE batch_id='{batch_id}';"
            )
        else:
            logger.warning(f"batch_id={batch_id} 는 이미 BQ에 적재됨 — 중복 실행 방지로 종료")
            return {
                "batch_id": batch_id,
                "status":   "skipped — already loaded",
            }

    logger.info(f"Loader 시작 — batch_id: {batch_id}")

    # pending도 BQ에는 적재 (AI 학습 및 스냅샷 포함)
    all_bakeries = allowed_bakeries + pending_bakeries

    try:
        # A. 스냅샷 (롤백 기준)
        snapshot_count = insert_bakery_snapshot(all_bakeries, batch_id, _bq_client)

        # B. 리뷰 원문 (AI 학습 입력)
        review_count = insert_reviews(reviews, batch_id, _bq_client)

        # C. 메타 히스토리 (AI 조인용)
        meta_count = insert_bakery_meta_history(all_bakeries, batch_id, _bq_client)

        # D. PostgreSQL 가게 행 생성/갱신 (메타 + float_rate만, AI 결과 컬럼은 건드리지 않음)
        pg_inserted, pg_updated = insert_bakeries_to_postgres(all_bakeries, _pg_conn)

        result = {
            "batch_id":        batch_id,
            "bq_snapshot":     snapshot_count,
            "bq_reviews":      review_count,
            "bq_meta_history": meta_count,
            "pg_inserted":     pg_inserted,
            "pg_updated":      pg_updated,
            "status":          "success",
        }
        logger.info(f"Loader 완료 — {result}")
        return result

    except Exception as e:
        logger.error(f"Loader 실패: {e}")
        if pg_conn is None and "_pg_conn" in dir():
            _pg_conn.rollback()
        raise

    finally:
        if pg_conn is None and "_pg_conn" in dir():
            _pg_conn.close()


if __name__ == "__main__":
    print(f"batch_id 예시: {generate_batch_id()}")
    print()
    print("적재 흐름 (v2):")
    print("  A. BQ bakery_snapshot     ← 롤백용 전체 스냅샷")
    print("  B. BQ bakery_review       ← AI 학습 리뷰 원문")
    print("  C. BQ bakery_meta_history ← AI 조인용 메타")
    print()
    print("  PostgreSQL → ai_result_loader에서 AI 결과와 함께 적재")
