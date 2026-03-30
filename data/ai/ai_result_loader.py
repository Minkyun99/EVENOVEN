"""
EvenOven 파이프라인 - AI Result Loader
역할:
  GCS ai_results 업로드 감지 (Cloud Storage Trigger)
  → BQ ai_result_history INSERT  (버전 기록)
  → BQ bakery_snapshot INSERT    (적재 직전 스냅샷)
  → PostgreSQL bakeries UPSERT   (메타 + AI 결과 한 번에)

트리거 방식:
  GCS 파일 업로드 완료 시 Cloud Run Job 자동 실행
  (Cloud Storage Pub/Sub Notification → Cloud Run)

  파일 경로 규칙:
  gs://evenoven-storage/ai_results/dt=YYYYMMDD/results.jsonl

  AI팀 결과 파일 포맷 (1줄 = 1가게):
  {
    "bakery_id":  "uuid-v5",
    "float_rate": 4.2,
    "text_rate":  3.8,
    "raw_data": {
      "keywords":        [...],
      "keyword_details": {...},
      "waiting":         {...},
      "review_keywords": [...]
    }
  }

Kafka 고도화 대비:
  ResultConsumer 인터페이스 추상화
  v1: GCSResultConsumer
  v2: KafkaResultConsumer (교체만 하면 됨)
"""

import os
import json
import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone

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
GCS_BUCKET       = os.getenv("GCS_BUCKET", "evenoven-storage")
GCS_AI_PREFIX    = os.getenv("GCS_AI_PREFIX", "ai_results")
BQ_PROJECT       = os.getenv("BQ_PROJECT", "evenoven")
BQ_DATASET       = os.getenv("BQ_DATASET", "evenoven_dataset")
PG_HOST          = os.getenv("PG_HOST")
PG_PORT          = os.getenv("PG_PORT", "5432")
PG_DB            = os.getenv("PG_DB")
PG_USER          = os.getenv("PG_USER")
PG_PASSWORD      = os.getenv("PG_PASSWORD")
PIPELINE_VERSION = os.getenv("PIPELINE_VERSION", "v1.0.0")


# ============================================================
# 배치 ID
# ============================================================

def generate_batch_id() -> str:
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"ai_batch_{today}"


# ============================================================
# ResultConsumer 인터페이스 (Kafka 고도화 대비 추상화)
# ============================================================

class ResultConsumer(ABC):
    @abstractmethod
    def consume(self, gcs_path: str) -> list[dict]:
        """AI 결과 파일 읽기 → list[dict] 반환"""
        raise NotImplementedError


class GCSResultConsumer(ResultConsumer):
    """v1: GCS JSONL 파일 직접 읽기"""

    def consume(self, gcs_path: str) -> list[dict]:
        from google.cloud import storage

        client     = storage.Client()
        bucket     = client.bucket(GCS_BUCKET)
        blob       = bucket.blob(gcs_path)
        results = []
        with blob.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    results.append(json.loads(line.strip()))

        logger.info(f"GCS 결과 파일 읽기 완료 — {len(results)}건 ({gcs_path})")
        return results


class KafkaResultConsumer(ResultConsumer):
    """v2: Kafka 토픽 구독 (고도화 시 교체)"""

    def consume(self, gcs_path: str = None) -> list[dict]:
        # topic: ai.result.updated
        raise NotImplementedError("v2 고도화 시 구현")


# ============================================================
# BQ 헬퍼
# ============================================================

def get_bq_client():
    from google.cloud import bigquery
    return bigquery.Client(project=BQ_PROJECT)


def _insert_rows(bq_client, table_id: str, rows: list[dict], label: str) -> int:
    if not rows:
        return 0
    errors = bq_client.insert_rows_json(table_id, rows)
    if errors:
        logger.error(f"BQ {label} insert 오류: {errors}")
        raise RuntimeError(f"BQ {label} insert 실패: {errors}")
    logger.info(f"BQ {label} INSERT 완료 — {len(rows)}건")
    return len(rows)


# ============================================================
# A. BQ ai_result_history INSERT (버전 기록)
# ============================================================

def insert_ai_result_history(
    results: list[dict],
    batch_id: str,
    gcs_path: str,
    bq_client,
) -> int:
    table_id = f"{BQ_PROJECT}.{BQ_DATASET}.ai_result_history"
    now      = datetime.now(timezone.utc).isoformat()

    rows = [{
        "bakery_id":        r["bakery_id"],
        "batch_id":         batch_id,
        "float_rate":       r.get("float_rate"),
        "text_rate":        r.get("text_rate"),
        "raw_data":         json.dumps(r.get("raw_data", {}), ensure_ascii=False),
        "gcs_source_path":  gcs_path,
        "loaded_to_pg_at":  None,   # PostgreSQL 적재 후 업데이트
        "loaded_at":        now,
    } for r in results]

    return _insert_rows(bq_client, table_id, rows, "ai_result_history")


# ============================================================
# B. BQ bakery_snapshot INSERT (PostgreSQL 적재 직전 스냅샷)
# ============================================================

def insert_pre_load_snapshot(
    merged: list[dict],
    batch_id: str,
    bq_client,
) -> int:
    """
    PostgreSQL UPSERT 직전 스냅샷
    merged = BQ bakery_meta_history + ai_result 합쳐진 최종값
    """
    table_id = f"{BQ_PROJECT}.{BQ_DATASET}.bakery_snapshot"
    now      = datetime.now(timezone.utc).isoformat()

    rows = [{
        "id":                 m.get("id"),
        "name":               m.get("name"),
        "category":           m.get("category"),
        "district":           m.get("district"),
        "road_address":       m.get("road_address"),
        "jibun_address":      m.get("jibun_address"),
        "phone":              m.get("phone"),
        "url":                m.get("url"),
        "slug":               m.get("slug"),
        "latitude":           m.get("latitude"),
        "longitude":          m.get("longitude"),
        "business_hours_raw": m.get("business_hours_raw"),
        "monday":             m.get("monday"),
        "tuesday":            m.get("tuesday"),
        "wednesday":          m.get("wednesday"),
        "thursday":           m.get("thursday"),
        "friday":             m.get("friday"),
        "saturday":           m.get("saturday"),
        "sunday":             m.get("sunday"),
        "float_rate":         m.get("float_rate"),
        "text_rate":          m.get("text_rate"),
        # raw_data: AI 결과 병합 (kakao_rate/naver_rate 포함)
        "raw_data":           json.dumps(m.get("raw_data", {}), ensure_ascii=False),
        "source":             m.get("source"),
        "source_place_id":    m.get("source_place_id"),
        "collected_at":       m.get("collected_at"),
        "batch_id":           batch_id,
        "snapped_at":         now,
    } for m in merged]

    return _insert_rows(bq_client, table_id, rows, "bakery_snapshot(pre-load)")


# ============================================================
# C. BQ bakery_meta_history에서 메타 조회
# AI 결과와 합쳐서 PostgreSQL에 넣을 최종 데이터 구성
# ============================================================

def fetch_latest_meta_from_bq(
    bakery_ids: list[str],
    bq_client,
) -> dict[str, dict]:
    """
    BQ bakery_meta_history에서 bakery_id별 최신 메타 조회
    Returns: {bakery_id: meta_dict}
    """
    if not bakery_ids:
        return {}

    id_list = ", ".join(f"'{bid}'" for bid in bakery_ids)
    query = f"""
        SELECT *
        FROM (
            SELECT *,
                ROW_NUMBER() OVER (
                    PARTITION BY id
                    ORDER BY collected_at DESC, loaded_at DESC
                ) AS rn
            FROM `{BQ_PROJECT}.{BQ_DATASET}.bakery_meta_history`
            WHERE id IN ({id_list})
        )
        WHERE rn = 1
    """
    try:
        rows = bq_client.query(query).result()
        return {row.id: dict(row) for row in rows}
    except Exception as e:
        logger.error(f"BQ bakery_meta_history 조회 실패: {e}")
        return {}


# ============================================================
# D. PostgreSQL UPSERT (메타 + AI 결과 한 번에)
# ============================================================

def get_pg_connection():
    import psycopg2
    return psycopg2.connect(
        host=PG_HOST, port=PG_PORT,
        dbname=PG_DB, user=PG_USER, password=PG_PASSWORD,
    )


BAKERIES_UPSERT_SQL = """
INSERT INTO bakeries (
    id, name, category, district, road_address, jibun_address, phone,
    url, slug, latitude, longitude,
    business_hours_raw, monday, tuesday, wednesday, thursday,
    friday, saturday, sunday,
    float_rate, text_rate, raw_data,
    source, source_place_id, collected_at,
    created_at, updated_at
) VALUES (
    %(id)s, %(name)s, %(category)s, %(district)s, %(road_address)s,
    %(jibun_address)s, %(phone)s,
    %(url)s, %(slug)s, %(latitude)s, %(longitude)s,
    %(business_hours_raw)s, %(monday)s, %(tuesday)s, %(wednesday)s,
    %(thursday)s, %(friday)s, %(saturday)s, %(sunday)s,
    %(float_rate)s, %(text_rate)s, %(raw_data)s,
    %(source)s, %(source_place_id)s, %(collected_at)s,
    %(created_at)s, %(updated_at)s
)
ON CONFLICT (id) DO UPDATE SET
    name                = EXCLUDED.name,
    category            = EXCLUDED.category,
    road_address        = EXCLUDED.road_address,
    phone               = EXCLUDED.phone,
    url                 = COALESCE(EXCLUDED.url,                bakeries.url),
    slug                = COALESCE(EXCLUDED.slug,               bakeries.slug),
    latitude            = COALESCE(EXCLUDED.latitude,           bakeries.latitude),
    longitude           = COALESCE(EXCLUDED.longitude,          bakeries.longitude),
    business_hours_raw  = COALESCE(EXCLUDED.business_hours_raw, bakeries.business_hours_raw),
    monday              = COALESCE(EXCLUDED.monday,             bakeries.monday),
    tuesday             = COALESCE(EXCLUDED.tuesday,            bakeries.tuesday),
    wednesday           = COALESCE(EXCLUDED.wednesday,          bakeries.wednesday),
    thursday            = COALESCE(EXCLUDED.thursday,           bakeries.thursday),
    friday              = COALESCE(EXCLUDED.friday,             bakeries.friday),
    saturday            = COALESCE(EXCLUDED.saturday,           bakeries.saturday),
    sunday              = COALESCE(EXCLUDED.sunday,             bakeries.sunday),
    float_rate          = EXCLUDED.float_rate,
    text_rate           = EXCLUDED.text_rate,
    raw_data            = EXCLUDED.raw_data,
    collected_at        = EXCLUDED.collected_at,
    updated_at          = EXCLUDED.updated_at
    -- rating은 백엔드가 (text_rate + float_rate + user_rate) / 3 으로 계산
    -- user_rate는 백엔드 전용, 파이프라인 건드리지 않음
RETURNING id, xmax
"""

def upsert_to_postgres(merged: list[dict], conn) -> tuple[int, int]:
    inserted = updated = 0
    now = datetime.now(timezone.utc).isoformat()

    with conn.cursor() as cur:
        for m in merged:
            m["raw_data"]   = json.dumps(m.get("raw_data", {}), ensure_ascii=False)
            m["created_at"] = now
            m["updated_at"] = now
            cur.execute(BAKERIES_UPSERT_SQL, m)
            row = cur.fetchone()
            if row and row[1] == 0:
                inserted += 1
            else:
                updated += 1

    conn.commit()
    logger.info(f"PostgreSQL UPSERT 완료 — INSERT: {inserted} / UPDATE: {updated}")
    return inserted, updated


# ============================================================
# 메인 실행
# Cloud Run Job 진입점 (GCS 트리거 시 gcs_path 환경변수로 전달)
# ============================================================

def run_ai_result_loader(
    gcs_path: str,
    consumer: ResultConsumer = None,
    bq_client=None,
    pg_conn=None,
) -> dict:
    """
    AI Result Loader 메인 실행

    Args:
        gcs_path:  트리거된 GCS 파일 경로
                   예: ai_results/dt=20260312/results.jsonl
        consumer:  ResultConsumer 구현체 (기본: GCSResultConsumer)
        bq_client: BigQuery 클라이언트
        pg_conn:   PostgreSQL 연결

    Returns:
        실행 결과 요약 dict
    """
    batch_id   = generate_batch_id()
    _consumer  = consumer  or GCSResultConsumer()
    _bq_client = bq_client or get_bq_client()
    _pg_conn   = pg_conn   or get_pg_connection()

    logger.info(f"AI Result Loader 시작 — batch_id: {batch_id}, path: {gcs_path}")

    try:
        # 1. GCS AI 결과 파일 읽기
        ai_results = _consumer.consume(gcs_path)
        if not ai_results:
            logger.warning("AI 결과 파일이 비어있음 — 스킵")
            return {"status": "skipped", "reason": "empty file"}

        bakery_ids = [r["bakery_id"] for r in ai_results]

        # 2. BQ에서 최신 메타 조회 (PostgreSQL 적재 전이므로 BQ가 유일한 소스)
        meta_map = fetch_latest_meta_from_bq(bakery_ids, _bq_client)

        # 3. 메타 + AI 결과 병합
        merged = []
        for r in ai_results:
            bid  = r["bakery_id"]
            meta = meta_map.get(bid, {})
            merged.append({
                **meta,
                "id":         bid,
                "float_rate": r.get("float_rate"),
                "text_rate":  r.get("text_rate"),
                "raw_data":   r.get("raw_data", {}),
            })

        # 4. BQ ai_result_history INSERT (버전 기록)
        history_count = insert_ai_result_history(
            ai_results, batch_id, gcs_path, _bq_client
        )

        # 5. BQ bakery_snapshot INSERT (PostgreSQL 적재 직전 스냅샷)
        snapshot_count = insert_pre_load_snapshot(merged, batch_id, _bq_client)

        # 6. PostgreSQL UPSERT (메타 + AI 결과 한 번에)
        # lat/lng NOT NULL 제약 — 좌표 없는 레코드는 BQ에만 보관, PostgreSQL 스킵
        pg_ready = [m for m in merged if m.get("latitude") is not None and m.get("longitude") is not None]
        skipped  = len(merged) - len(pg_ready)
        if skipped:
            logger.warning(f"lat/lng 없는 레코드 {skipped}건 → PostgreSQL 스킵 (BQ에만 적재)")
        inserted, updated = upsert_to_postgres(pg_ready, _pg_conn)

        result = {
            "batch_id":        batch_id,
            "gcs_path":        gcs_path,
            "ai_results":      len(ai_results),
            "bq_history":      history_count,
            "bq_snapshot":     snapshot_count,
            "pg_inserted":     inserted,
            "pg_updated":      updated,
            "status":          "success",
        }
        logger.info(f"AI Result Loader 완료 — {result}")
        return result

    except Exception as e:
        logger.error(f"AI Result Loader 실패: {e}")
        if pg_conn is None:
            _pg_conn.rollback()
        raise

    finally:
        if pg_conn is None:
            _pg_conn.close()


# ============================================================
# Cloud Run Job 진입점
# GCS 트리거 → Pub/Sub → Cloud Run Job
# 환경변수 GCS_TRIGGER_PATH로 파일 경로 전달
# ============================================================

if __name__ == "__main__":
    gcs_path = os.getenv("GCS_TRIGGER_PATH")

    if not gcs_path:
        print("GCS_TRIGGER_PATH 환경변수 필요")
        print("예: ai_results/dt=20260312/results.jsonl")
    else:
        result = run_ai_result_loader(gcs_path)
        print(f"완료: {result}")
