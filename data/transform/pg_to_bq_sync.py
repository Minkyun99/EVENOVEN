"""
EvenOven 파이프라인 - PostgreSQL → BQ 일일 동기화
역할:
  PostgreSQL bakeries 전체 → BQ bakery_snapshot INSERT
  AI 결과(text_rate, raw_data)까지 반영된 완성본 스냅샷을 BQ에 적재.
  RAG/벡터 검색팀이 BQ에서 최신 완성본 조회 가능.

실행 방식:
  Cloud Scheduler → Cloud Run Job (매일 새벽 1회)
  또는 수동 실행:
    python pg_to_bq_sync.py
    python pg_to_bq_sync.py --batch-id pg_sync_20260320  # batch_id 지정

BQ 조회 (최신 완성본):
  SELECT *
  FROM `evenoven.evenoven_dataset.bakery_snapshot`
  WHERE batch_id = (
      SELECT batch_id
      FROM `evenoven.evenoven_dataset.bakery_snapshot`
      WHERE batch_id LIKE 'pg_sync_%'
      ORDER BY snapped_at DESC
      LIMIT 1
  )
  AND latitude IS NOT NULL
  AND longitude IS NOT NULL;
"""

import argparse
import logging
import os
import json
import time
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

BQ_PROJECT   = os.getenv("BQ_PROJECT", "evenoven")
BQ_DATASET   = os.getenv("BQ_DATASET", "evenoven_dataset")
GCS_CREDENTIALS = os.getenv("GCS_CREDENTIALS_PATH", "./google.json")
PG_HOST      = os.getenv("PG_HOST")
PG_PORT     = os.getenv("PG_PORT", "5432")
PG_DB       = os.getenv("PG_DB")
PG_USER     = os.getenv("PG_USER")
PG_PASSWORD = os.getenv("PG_PASSWORD")

CHUNK_SIZE  = 1000  # BQ streaming insert 단위


# ============================================================
# 1. PostgreSQL 전체 조회
# ============================================================

_PG_SELECT_SQL = """
SELECT
    id::text, name, category, district,
    road_address, jibun_address, phone, url, slug,
    latitude, longitude,
    business_hours_raw,
    monday, tuesday, wednesday, thursday,
    friday, saturday, sunday,
    float_rate, text_rate, raw_data
FROM bakeries
ORDER BY id
"""


def fetch_all_bakeries(pg_conn) -> list[dict]:
    """PostgreSQL bakeries 전체 조회."""
    import psycopg2.extras
    with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(_PG_SELECT_SQL)
        rows = [dict(r) for r in cur.fetchall()]
    logger.info(f"PostgreSQL 조회 완료 — {len(rows)}건")
    return rows


# ============================================================
# 2. BQ bakery_snapshot INSERT
# ============================================================

def _insert_chunk(bq_client, table_id: str, chunk: list[dict],
                  label: str, max_retries: int = 3) -> None:
    row_ids = [r.pop("_insert_id") for r in chunk]
    for attempt in range(1, max_retries + 1):
        errors = bq_client.insert_rows_json(table_id, chunk, row_ids=row_ids)
        if not errors:
            return
        wait = 2 ** attempt
        logger.warning(f"BQ {label} insert 실패 (시도 {attempt}/{max_retries}), "
                       f"{wait}초 후 재시도: {errors[:2]}")
        if attempt == max_retries:
            raise RuntimeError(f"BQ {label} insert 최종 실패: {errors[:2]}")
        time.sleep(wait)


def insert_snapshot_to_bq(bakeries: list[dict], batch_id: str, bq_client) -> int:
    """
    PostgreSQL에서 읽은 완성본 데이터를 BQ bakery_snapshot에 INSERT.
    text_rate / raw_data(keywords, wating) 모두 반영된 상태.
    """
    table_id = f"{BQ_PROJECT}.{BQ_DATASET}.bakery_snapshot"
    now = datetime.now(timezone.utc).isoformat()

    rows = []
    for b in bakeries:
        raw_data = b.get("raw_data") or "{}"
        # raw_data가 dict로 역직렬화된 경우 재직렬화
        if isinstance(raw_data, dict):
            raw_data = json.dumps(raw_data, ensure_ascii=False)

        rows.append({
            "_insert_id":         f"{batch_id}_{b['id']}",
            "id":                 b["id"],
            "name":               b["name"],
            "category":           b.get("category"),
            "district":           b.get("district"),
            "road_address":       b["road_address"],
            "jibun_address":      b.get("jibun_address"),
            "phone":              b.get("phone"),
            "url":                b.get("url"),
            "slug":               b.get("slug"),
            "latitude":           float(b["latitude"])  if b.get("latitude")  is not None else None,
            "longitude":          float(b["longitude"]) if b.get("longitude") is not None else None,
            "business_hours_raw": b.get("business_hours_raw"),
            "monday":             b.get("monday"),
            "tuesday":            b.get("tuesday"),
            "wednesday":          b.get("wednesday"),
            "thursday":           b.get("thursday"),
            "friday":             b.get("friday"),
            "saturday":           b.get("saturday"),
            "sunday":             b.get("sunday"),
            "float_rate":         float(b["float_rate"])  if b.get("float_rate")  is not None else None,
            "text_rate":          float(b["text_rate"])   if b.get("text_rate")   is not None else None,
            "raw_data":           raw_data,
            # PG에는 source/source_place_id/collected_at 없음
            "source":             None,
            "source_place_id":    None,
            "collected_at":       None,
            "batch_id":           batch_id,
            "snapped_at":         now,
        })

    total = len(rows)
    total_chunks = -(-total // CHUNK_SIZE)
    for i in range(0, total, CHUNK_SIZE):
        chunk = rows[i:i + CHUNK_SIZE]
        label = f"pg_sync chunk {i // CHUNK_SIZE + 1}/{total_chunks}"
        _insert_chunk(bq_client, table_id, chunk, label)

    logger.info(f"BQ bakery_snapshot INSERT 완료 — {total}건 (batch_id={batch_id})")
    return total


# ============================================================
# 3. 메인
# ============================================================

def generate_batch_id() -> str:
    now = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return f"pg_sync_{now}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--batch-id", default=None,
        help="BQ batch_id (없으면 pg_sync_YYYYMMDD 자동 생성)",
    )
    args = parser.parse_args()

    import psycopg2
    from google.cloud import bigquery

    batch_id = args.batch_id or generate_batch_id()
    logger.info(f"PG → BQ 동기화 시작 — batch_id={batch_id}")

    pg_conn   = psycopg2.connect(
        host=PG_HOST, port=PG_PORT,
        dbname=PG_DB, user=PG_USER, password=PG_PASSWORD,
    )
    from google.oauth2 import service_account
    _creds    = service_account.Credentials.from_service_account_file(GCS_CREDENTIALS)
    bq_client = bigquery.Client(project=BQ_PROJECT, credentials=_creds)

    try:
        bakeries = fetch_all_bakeries(pg_conn)
        if not bakeries:
            logger.warning("PostgreSQL에 데이터 없음 — 종료")
            return

        count = insert_snapshot_to_bq(bakeries, batch_id, bq_client)
        logger.info(f"완료 — {count}건 적재 (batch_id={batch_id})")

    except Exception as e:
        logger.error(f"실패: {e}")
        raise
    finally:
        pg_conn.close()


if __name__ == "__main__":
    main()
