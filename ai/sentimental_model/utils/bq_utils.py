# -*- coding: utf-8 -*-
import json
from pathlib import Path
from typing import List, Dict, Any

import pandas as pd
from google.cloud import bigquery
from google.oauth2 import service_account


def load_config(config_path: str) -> dict:
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_bq_client(project_id: str, credential_path: str) -> bigquery.Client:
    """
    credential_path는 보통 config에서 ../credentials/... 형태로 들어오므로
    프로젝트 루트 기준으로 절대경로로 변환해서 사용
    """
    root_dir = Path(__file__).resolve().parent.parent
    cred_path = (root_dir / credential_path).resolve()

    if not cred_path.exists():
        raise FileNotFoundError(f"GCP 인증 키 파일이 없습니다: {cred_path}")

    credentials = service_account.Credentials.from_service_account_file(str(cred_path))
    return bigquery.Client(project=project_id, credentials=credentials)


def fetch_recent_batch_ids(client: bigquery.Client, limit: int = 100) -> List[str]:
    query = f"""
    SELECT DISTINCT batch_id
    FROM `evenoven.evenoven_dataset.bakery_review`
    ORDER BY batch_id DESC
    LIMIT {limit}
    """
    df = client.query(query).to_dataframe()
    if df.empty:
        return []
    return df["batch_id"].astype(str).tolist()


def fetch_training_reviews_snapshot(client: bigquery.Client) -> pd.DataFrame:
    """
    학습용 데이터 (카카오맵 리뷰 기반)

    수정 사항:
    - bakery_meta_history JOIN 시 batch_id 조건 추가
      → 없으면 같은 가게가 배치 수만큼 중복 조인됨 (카르테시안 곱)
    - bakery_review 중복 dedup 추가 (같은 리뷰 재수집 대응)
      → ROW_NUMBER() OVER (PARTITION BY id ORDER BY loaded_at DESC)
    """
    query = """
    WITH latest_reviews AS (
        SELECT * EXCEPT(rn)
        FROM (
            SELECT *,
                ROW_NUMBER() OVER (
                    PARTITION BY id
                    ORDER BY loaded_at DESC
                ) AS rn
            FROM `evenoven.evenoven_dataset.bakery_review`
        )
        WHERE rn = 1
    ),
    latest_meta AS (
        SELECT * EXCEPT(rn)
        FROM (
            SELECT *,
                ROW_NUMBER() OVER (
                    PARTITION BY id
                    ORDER BY loaded_at DESC
                ) AS rn
            FROM `evenoven.evenoven_dataset.bakery_meta_history`
        )
        WHERE rn = 1
    )
    SELECT
        r.bakery_id,
        b.name AS place_name,
        r.content AS review_content,
        r.score AS score_original
    FROM latest_reviews r
    JOIN latest_meta b
        ON r.bakery_id = b.id
    WHERE r.source = 'kakao_map'
      AND r.content IS NOT NULL
      AND r.score IS NOT NULL
    """

    print("📥 카카오맵 학습용 데이터 추출 중...")
    df = client.query(query).to_dataframe()

    before_count = len(df)
    df = df.drop_duplicates(subset=["review_content"], keep="first").reset_index(drop=True)
    after_count = len(df)

    print(
        f"✨ 학습용 중복 제거 완료: {before_count}행 -> {after_count}행 "
        f"(총 {before_count - after_count}개 삭제)"
    )
    return df


def fetch_bakery_reviews_for_inference(
    client: bigquery.Client,
    target_batches: List[str],
) -> List[Dict[str, Any]]:
    """
    추론용 데이터 (bakery 단위 리뷰 묶음)

    수정 사항:
    - bakery_review 중복 dedup CTE 추가
      → 같은 리뷰가 재수집되면 최신 버전만 사용
    - bakery_snapshot 최신 pg_sync 기준으로 가게 메타 조회
    - target_batches 파라미터는 외부 인터페이스 유지 목적으로 보존
      (현재 쿼리는 pg_sync 전체 기준이므로 내부에서 미사용)
    """
    query = """
    WITH latest_reviews AS (
        SELECT * EXCEPT(rn)
        FROM (
            SELECT *,
                ROW_NUMBER() OVER (
                    PARTITION BY id
                    ORDER BY loaded_at DESC
                ) AS rn
            FROM `evenoven.evenoven_dataset.bakery_review`
        )
        WHERE rn = 1
    )
    SELECT
        b.id         AS bakery_id,
        b.name       AS place_name,
        b.raw_data,
        ARRAY_AGG(
            STRUCT(
                r.content           AS review_content,
                r.score             AS score_original,
                STRUCT(
                    r.visit_date    AS date,
                    r.visit_day     AS day,
                    r.time_of_visit,
                    r.reservation_status,
                    r.waiting_time,
                    r.purpose       AS purpose_1,
                    r.visitor_type  AS visitor_type_1
                ) AS visit_details
            )
        ) AS reviews
    FROM `evenoven.evenoven_dataset.bakery_snapshot` b
    JOIN latest_reviews r
        ON r.bakery_id = b.id
    WHERE b.batch_id = (
        SELECT batch_id
        FROM `evenoven.evenoven_dataset.bakery_snapshot`
        WHERE batch_id LIKE 'pg_sync_%'
        ORDER BY snapped_at DESC
        LIMIT 1
    )
    AND r.content IS NOT NULL
    GROUP BY b.id, b.name, b.raw_data
    """

    print("📥 추론용 bakery 리뷰 데이터 로드 및 파싱 시작...")
    rows = client.query(query).result()

    final_data = []
    for row in rows:
        raw = json.loads(row.raw_data or "{}")
        data_item = {
            "bakery_id":       row.bakery_id,
            "place_name":      row.place_name,
            "review_keywords": raw.get("review_keywords", []),
            "reviews":         [dict(r) for r in row.reviews],
        }
        final_data.append(data_item)

    processed_df = pd.DataFrame(final_data)
    if not processed_df.empty:
        processed_df = processed_df.drop_duplicates(subset=["bakery_id"], keep="first")
        final_data = processed_df.to_dict("records")

    print(f"🎉 성공! 중복 제거 후 총 {len(final_data)}개의 가게 데이터를 확보했습니다.")
    return final_data