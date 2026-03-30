"""
BQ bakery_snapshot → PostgreSQL bakeries INSERT (1회성 실행 스크립트)

BQ에 이미 적재된 가게 데이터를 PostgreSQL에 밀어넣는 스크립트.
AI 결과(text_rate, raw_data)는 NULL/'{}' 초기값으로 세팅됨.

실행:
    python pg_load_from_bq.py                          # 최신 batch_id 자동 선택
    python pg_load_from_bq.py --batch-id batch_20260323  # 특정 batch_id 지정
"""

import argparse
import logging
import os
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

BQ_PROJECT = os.getenv("BQ_PROJECT", "evenoven")
BQ_DATASET = os.getenv("BQ_DATASET", "evenoven_dataset")
PG_HOST     = os.getenv("PG_HOST")
PG_PORT     = os.getenv("PG_PORT", "5432")
PG_DB       = os.getenv("PG_DB")
PG_USER     = os.getenv("PG_USER")
PG_PASSWORD = os.getenv("PG_PASSWORD")


def fetch_bakeries_from_bq(bq_client, batch_id: str) -> list[dict]:
    """BQ bakery_snapshot에서 해당 batch_id의 가게 전체 조회."""
    query = f"""
        SELECT
            id, name, category, district,
            road_address, jibun_address, phone, url, slug,
            latitude, longitude,
            business_hours_raw,
            monday, tuesday, wednesday, thursday,
            friday, saturday, sunday,
            float_rate, raw_data
        FROM `{BQ_PROJECT}.{BQ_DATASET}.bakery_snapshot`
        WHERE batch_id = @batch_id
    """
    from google.cloud import bigquery
    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("batch_id", "STRING", batch_id)
        ]
    )
    rows = list(bq_client.query(query, job_config=job_config))
    logger.info(f"BQ에서 {len(rows)}개 가게 조회 완료 (batch_id={batch_id})")
    return [dict(r) for r in rows]


def get_latest_batch_id(bq_client) -> str:
    """BQ bakery_snapshot에서 가장 최근 batch_id 조회."""
    query = f"""
        SELECT batch_id
        FROM `{BQ_PROJECT}.{BQ_DATASET}.bakery_snapshot`
        WHERE batch_id LIKE 'batch_%'
        ORDER BY snapped_at DESC
        LIMIT 1
    """
    rows = list(bq_client.query(query))
    if not rows:
        raise RuntimeError("BQ bakery_snapshot이 비어있습니다.")
    return rows[0]["batch_id"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch-id", default=None, help="적재할 batch_id (없으면 최신 자동 선택)")
    args = parser.parse_args()

    from google.cloud import bigquery
    from google.oauth2 import service_account
    import psycopg2
    from loader import insert_bakeries_to_postgres

    cred_path = os.getenv("GCS_CREDENTIALS_PATH", "./google.json")
    _creds = service_account.Credentials.from_service_account_file(cred_path)
    bq_client = bigquery.Client(project=BQ_PROJECT, credentials=_creds)
    pg_conn   = psycopg2.connect(
        host=PG_HOST, port=PG_PORT,
        dbname=PG_DB, user=PG_USER, password=PG_PASSWORD,
    )

    try:
        batch_id = args.batch_id or get_latest_batch_id(bq_client)
        logger.info(f"대상 batch_id: {batch_id}")

        bakeries = fetch_bakeries_from_bq(bq_client, batch_id)
        if not bakeries:
            logger.warning("조회된 가게 없음 — 종료")
            return

        inserted, updated = insert_bakeries_to_postgres(bakeries, pg_conn)
        logger.info(f"완료 — INSERT: {inserted} / UPDATE: {updated}")

    except Exception as e:
        logger.error(f"실패: {e}")
        pg_conn.rollback()
        raise
    finally:
        pg_conn.close()


if __name__ == "__main__":
    main()
