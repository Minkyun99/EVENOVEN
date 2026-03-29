from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from google.cloud import bigquery
from google.oauth2 import service_account

logger = logging.getLogger("evenoven.ai.sync_bakery_snapshot_to_vectordb")


# =========================================================
# Result model
# =========================================================

@dataclass
class SyncResult:
    fetched_rows: int
    uploaded_count: int
    pgvector_upserted_count: int
    batch_id: Optional[str]
    collection_name: str
    skipped: bool = False
    skip_reason: Optional[str] = None


# =========================================================
# Env helpers
# =========================================================

def _env_str(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip()


def _env_int(name: str, default: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw.strip())
    except Exception:
        return default


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "y", "yes", "on"}


# =========================================================
# JSON / value helpers
# =========================================================

def safe_json_loads(value: Any) -> Dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return {}
        try:
            loaded = json.loads(value)
            return loaded if isinstance(loaded, dict) else {}
        except Exception:
            logger.warning("safe_json_loads failed", exc_info=True)
            return {}
    return {}


def safe_json_loads_any(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
        try:
            return json.loads(value)
        except Exception:
            logger.warning("safe_json_loads_any failed", exc_info=True)
            return None
    return value


def _safe_str(value: Any, default: str = "") -> str:
    if value is None:
        return default
    try:
        s = str(value).strip()
        return s if s else default
    except Exception:
        return default


def _safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "None"):
        return default
    try:
        return float(value)
    except Exception:
        try:
            return float(str(value).replace(",", "").strip())
        except Exception:
            return default


def _safe_int(value: Any, default: Optional[int] = None) -> Optional[int]:
    if value in (None, "", "None"):
        return default
    try:
        return int(value)
    except Exception:
        try:
            return int(float(str(value).replace(",", "").strip()))
        except Exception:
            return default


def _take_non_empty(items: List[str], limit: int) -> List[str]:
    result: List[str] = []
    for item in items:
        item = _safe_str(item)
        if item:
            result.append(item)
        if len(result) >= limit:
            break
    return result


def _dedupe_keep_order(items: List[str]) -> List[str]:
    seen = set()
    result = []
    for item in items:
        key = _safe_str(item)
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(key)
    return result


def _truncate_text(text: str, limit: int = 160) -> str:
    s = _safe_str(text)
    if len(s) <= limit:
        return s
    return s[: limit - 3] + "..."


# =========================================================
# BigQuery client
# =========================================================

def get_bigquery_client() -> bigquery.Client:
    project_id = _env_str("GCP_PROJECT_ID", "")
    key_path = _env_str("GOOGLE_APPLICATION_CREDENTIALS", "") or _env_str("GCP_KEY_PATH", "")

    if key_path:
        credentials = service_account.Credentials.from_service_account_file(key_path)
        logger.info("BigQuery client init with service account file: %s", key_path)
        return bigquery.Client(project=project_id or None, credentials=credentials)

    logger.info("BigQuery client init with default credentials")
    return bigquery.Client(project=project_id or None)


# =========================================================
# BigQuery config
# =========================================================

def get_bq_project_id() -> str:
    project_id = _env_str("GCP_PROJECT_ID", "")
    if not project_id:
        raise RuntimeError("GCP_PROJECT_ID 환경변수가 필요합니다.")
    return project_id


def get_bq_dataset() -> str:
    dataset = _env_str("BQ_DATASET", "") or _env_str("BIGQUERY_DATASET", "")
    if not dataset:
        raise RuntimeError("BQ_DATASET 환경변수가 필요합니다.")
    return dataset


def get_bq_review_table() -> str:
    return (
        _env_str("BQ_REVIEW_TABLE", "")
        or _env_str("BIGQUERY_REVIEW_TABLE", "")
        or "bakery_review"
    )


def get_bq_meta_table() -> str:
    return (
        _env_str("BQ_META_TABLE", "")
        or _env_str("BIGQUERY_META_TABLE", "")
        or "bakery_meta_history"
    )


def get_bq_snapshot_table() -> str:
    return (
        _env_str("BQ_SNAPSHOT_TABLE", "")
        or _env_str("BIGQUERY_SNAPSHOT_TABLE", "")
        or "bakery_snapshot"
    )


# =========================================================
# Batch lookup
# =========================================================

def fetch_latest_batch_ids(
    client: bigquery.Client,
    project_id: str,
    dataset: str,
    review_table: str,
    limit: int = 1,
) -> List[str]:
    snapshot_table = get_bq_snapshot_table()

    query = f"""
    SELECT batch_id
    FROM `{project_id}.{dataset}.{snapshot_table}`
    WHERE batch_id LIKE 'pg_sync_%'
    GROUP BY batch_id
    ORDER BY MAX(snapped_at) DESC
    LIMIT @limit
    """

    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("limit", "INT64", limit),
        ]
    )

    rows = client.query(query, job_config=job_config).result()
    batch_ids = [_safe_str(row.batch_id) for row in rows if _safe_str(row.batch_id)]
    logger.info("latest batch ids fetched from bakery_snapshot: %s", batch_ids)
    return batch_ids


def fetch_latest_bakery_snapshot_batch_id() -> Optional[str]:
    client = get_bigquery_client()
    project_id = get_bq_project_id()
    dataset = get_bq_dataset()
    review_table = get_bq_review_table()

    batch_ids = fetch_latest_batch_ids(
        client=client,
        project_id=project_id,
        dataset=dataset,
        review_table=review_table,
        limit=1,
    )
    return batch_ids[0] if batch_ids else None


# =========================================================
# Keyword / raw-data extraction
# =========================================================

def _extract_keywords_from_raw(raw: Dict[str, Any]) -> List[str]:
    if not isinstance(raw, dict):
        return []

    keywords = raw.get("keywords")
    if isinstance(keywords, list) and keywords:
        return _dedupe_keep_order([_safe_str(x) for x in keywords if _safe_str(x)])

    keyword_details = raw.get("keyword_details")
    if not isinstance(keyword_details, dict):
        return []

    final_keywords = keyword_details.get("final_keywords")
    if isinstance(final_keywords, list) and final_keywords:
        return _dedupe_keep_order([_safe_str(x) for x in final_keywords if _safe_str(x)])

    merged: List[str] = []
    for key in [
        "menu_labels",
        "store_labels",
        "taste_labels",
        "texture_labels",
        "topping_labels",
    ]:
        value = keyword_details.get(key)
        if isinstance(value, list):
            merged.extend([_safe_str(x) for x in value if _safe_str(x)])

    return _dedupe_keep_order(merged)


def _extract_keywords(value: Any) -> List[str]:
    """
    keywords를 list[str] 형태로 정규화한다.
    - list
    - JSON 문자열(list)
    - dict 형태면 내부 list를 평탄화
    """
    if value is None:
        return []

    if isinstance(value, list):
        return _dedupe_keep_order([_safe_str(x) for x in value if _safe_str(x)])

    if isinstance(value, str):
        value = value.strip()
        if not value:
            return []
        try:
            loaded = json.loads(value)
            return _extract_keywords(loaded)
        except Exception:
            return []

    if isinstance(value, dict):
        merged: List[str] = []
        for v in value.values():
            if isinstance(v, list):
                merged.extend([_safe_str(x) for x in v if _safe_str(x)])
        return _dedupe_keep_order(merged)

    return []


def _extract_keyword_details(value: Any) -> Dict[str, Any]:
    """
    keyword_details를 dict 형태로 정규화한다.

    value는 다음 중 하나:
    - raw_data 전체 dict
    - raw_data["keyword_details"] dict
    - BQ JSON_EXTRACT 결과 문자열
    """
    if value is None:
        return {}

    if isinstance(value, dict):
        if "keyword_details" in value and isinstance(value.get("keyword_details"), dict):
            value = value.get("keyword_details")

        result: Dict[str, Any] = {}
        for key, val in value.items():
            if isinstance(val, list):
                result[key] = _dedupe_keep_order([_safe_str(x) for x in val if _safe_str(x)])
            elif isinstance(val, dict):
                result[key] = val
            else:
                result[key] = val

        final_keywords = result.get("final_keywords")
        if not isinstance(final_keywords, list):
            result["final_keywords"] = []
        else:
            result["final_keywords"] = _dedupe_keep_order(
                [_safe_str(x) for x in final_keywords if _safe_str(x)]
            )

        keyword_stats = result.get("keyword_stats")
        if not isinstance(keyword_stats, dict):
            result["keyword_stats"] = {}

        return result

    if isinstance(value, str):
        value = value.strip()
        if not value:
            return {}
        try:
            loaded = json.loads(value)
            return _extract_keyword_details(loaded)
        except Exception:
            logger.warning("keyword_details json parse failed", exc_info=True)
            return {}

    return {}


def _extract_waiting_prediction(value: Any) -> Dict[str, Any]:
    loaded = safe_json_loads_any(value)
    return loaded if isinstance(loaded, dict) else {}


def _extract_review_keywords(value: Any) -> List[Dict[str, Any]]:
    """
    review_keywords를 [{keyword, count}, ...] 형태로 정규화.
    """
    if value is None:
        return []

    if isinstance(value, str):
        value = value.strip()
        if not value:
            return []
        try:
            value = json.loads(value)
        except Exception:
            return []

    if not isinstance(value, list):
        return []

    result: List[Dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        kw = _safe_str(item.get("keyword")).strip('"\'')
        if not kw:
            continue
        cnt = _safe_int(item.get("count"), 0) or 0
        result.append({"keyword": kw, "count": cnt})
    return result


def _extract_rating(row: Dict[str, Any], raw: Dict[str, Any]) -> Optional[float]:
    float_rate = row.get("float_rate")
    if float_rate not in (None, "", "None"):
        try:
            return float(float_rate)
        except Exception:
            pass

    text_rate = row.get("text_rate")
    if text_rate not in (None, "", "None"):
        try:
            return float(text_rate)
        except Exception:
            pass

    raw_rating = raw.get("rating")
    if raw_rating not in (None, "", "None"):
        try:
            return float(raw_rating)
        except Exception:
            pass

    return None


# =========================================================
# view_for_vector 직접 조회
# =========================================================

def fetch_view_for_vector_rows(
    client: bigquery.Client,
    project_id: str,
    dataset: str,
    view_name: str = "view_for_vector",
) -> List[Dict[str, Any]]:
    """
    view_for_vector를 직접 조회해서
    keywords / keyword_details / review_keywords / waiting_prediction 을
    top-level 컬럼에서 우선 읽는다.
    """
    query = f"""
    SELECT *
    FROM `{project_id}.{dataset}.{view_name}`
    """

    try:
        rows = client.query(query).result()
    except Exception:
        logger.exception(
            "fetch_view_for_vector_rows failed | view=%s.%s.%s",
            project_id,
            dataset,
            view_name,
        )
        return []

    final_data: List[Dict[str, Any]] = []

    for row in rows:
        row_dict = dict(row.items())

        raw = safe_json_loads(row_dict.get("raw_data"))

        # view top-level 컬럼 우선
        keyword_details = _extract_keyword_details(row_dict.get("keyword_details"))
        keywords = _extract_keywords(row_dict.get("keywords"))
        waiting_prediction = _extract_waiting_prediction(row_dict.get("waiting_prediction"))
        review_keywords = _extract_review_keywords(row_dict.get("review_keywords"))

        # fallback
        if not keyword_details:
            keyword_details = _extract_keyword_details(raw)

        if not keywords:
            keywords = _extract_keywords_from_raw(raw)

        if not keywords and isinstance(keyword_details, dict):
            final_keywords = keyword_details.get("final_keywords")
            if isinstance(final_keywords, list):
                keywords = _dedupe_keep_order([_safe_str(x) for x in final_keywords if _safe_str(x)])

        if not waiting_prediction:
            waiting_prediction = _extract_waiting_prediction(raw.get("waiting_prediction"))

        if not review_keywords:
            review_keywords = _extract_review_keywords(raw.get("review_keywords"))

        rk_total = sum(rk.get("count") or 0 for rk in review_keywords if isinstance(rk, dict))

        merged_raw = dict(raw) if isinstance(raw, dict) else {}
        merged_raw["keywords"] = keywords
        merged_raw["keyword_details"] = keyword_details
        merged_raw["review_keywords"] = review_keywords
        merged_raw["waiting_prediction"] = waiting_prediction
        merged_raw["category"] = _safe_str(row_dict.get("category"))
        merged_raw["district"] = _safe_str(row_dict.get("district"))
        merged_raw["road_address"] = _safe_str(row_dict.get("road_address"))
        merged_raw["jibun_address"] = _safe_str(row_dict.get("jibun_address"))
        merged_raw["phone"] = _safe_str(row_dict.get("phone"))
        merged_raw["latitude"] = _safe_float(row_dict.get("latitude"))
        merged_raw["longitude"] = _safe_float(row_dict.get("longitude"))
        merged_raw["float_rate"] = row_dict.get("float_rate")
        merged_raw["text_rate"] = row_dict.get("text_rate")

        final_data.append(
            {
                "bakery_id": _safe_str(row_dict.get("id")),
                "place_name": _safe_str(row_dict.get("name")),
                "batch_id": _safe_str(row_dict.get("batch_id")),
                "category": _safe_str(row_dict.get("category")),
                "district": _safe_str(row_dict.get("district")),
                "road_address": _safe_str(row_dict.get("road_address")),
                "jibun_address": _safe_str(row_dict.get("jibun_address")),
                "phone": _safe_str(row_dict.get("phone")),
                "slug": _safe_str(row_dict.get("slug") or merged_raw.get("slug")),
                "latitude": _safe_float(row_dict.get("latitude")),
                "longitude": _safe_float(row_dict.get("longitude")),
                "float_rate": row_dict.get("float_rate"),
                "text_rate": row_dict.get("text_rate"),
                "snapped_at": row_dict.get("snapped_at"),
                "raw_data": merged_raw,
                "keywords": keywords,
                "keyword_details": keyword_details,
                "review_keywords": review_keywords,
                "review_count": rk_total if rk_total > 0 else None,
                "waiting_prediction": waiting_prediction,
            }
        )

    logger.info(
        "fetch_view_for_vector_rows completed | view=%s | rows=%s",
        view_name,
        len(final_data),
    )
    return final_data


# =========================================================
# Snapshot fetch
# =========================================================

def fetch_bakery_snapshot_rows(
    client: bigquery.Client,
    project_id: str,
    dataset: str,
    batch_ids: List[str],
) -> List[Dict[str, Any]]:
    if not batch_ids:
        return []

    target_batch_id = _safe_str(batch_ids[0])
    if not target_batch_id:
        return []

    snapshot_table = get_bq_snapshot_table()

    query = f"""
    WITH latest_snapshot AS (
        SELECT * EXCEPT(rn)
        FROM (
            SELECT
                *,
                ROW_NUMBER() OVER (
                    PARTITION BY id
                    ORDER BY snapped_at DESC, batch_id DESC
                ) AS rn
            FROM `{project_id}.{dataset}.{snapshot_table}`
            WHERE batch_id = @target_batch_id
        )
        WHERE rn = 1
    )
    SELECT
        id AS bakery_id,
        name AS place_name,
        category,
        district,
        road_address,
        jibun_address,
        phone,
        slug,
        latitude,
        longitude,
        float_rate,
        text_rate,
        raw_data,
        batch_id,
        snapped_at
    FROM latest_snapshot
    WHERE latitude IS NOT NULL
      AND longitude IS NOT NULL
    """

    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("target_batch_id", "STRING", target_batch_id),
        ]
    )

    rows = client.query(query, job_config=job_config).result()

    final_data: List[Dict[str, Any]] = []
    for row in rows:
        raw = safe_json_loads(row.raw_data)

        keywords = _extract_keywords_from_raw(raw)
        keyword_details = _extract_keyword_details(raw)
        review_keywords = _extract_review_keywords(raw.get("review_keywords"))
        waiting_prediction = _extract_waiting_prediction(raw.get("waiting_prediction"))

        rk_total = sum(int(rk.get("count") or 0) for rk in review_keywords if isinstance(rk, dict))

        merged_raw = dict(raw) if isinstance(raw, dict) else {}
        merged_raw["keywords"] = keywords
        merged_raw["keyword_details"] = keyword_details
        merged_raw["review_keywords"] = review_keywords
        merged_raw["waiting_prediction"] = waiting_prediction
        merged_raw["category"] = _safe_str(row.category)
        merged_raw["district"] = _safe_str(row.district)
        merged_raw["road_address"] = _safe_str(row.road_address)
        merged_raw["jibun_address"] = _safe_str(row.jibun_address)
        merged_raw["phone"] = _safe_str(row.phone)
        merged_raw["slug"] = _safe_str(row.slug)
        merged_raw["latitude"] = _safe_float(row.latitude)
        merged_raw["longitude"] = _safe_float(row.longitude)
        merged_raw["float_rate"] = row.float_rate
        merged_raw["text_rate"] = row.text_rate

        final_data.append(
            {
                "bakery_id": _safe_str(row.bakery_id),
                "place_name": _safe_str(row.place_name),
                "batch_id": _safe_str(row.batch_id),
                "category": _safe_str(row.category),
                "district": _safe_str(row.district),
                "road_address": _safe_str(row.road_address),
                "jibun_address": _safe_str(row.jibun_address),
                "phone": _safe_str(row.phone),
                "slug": _safe_str(row.slug),
                "latitude": _safe_float(row.latitude),
                "longitude": _safe_float(row.longitude),
                "float_rate": row.float_rate,
                "text_rate": row.text_rate,
                "snapped_at": row.snapped_at,
                "raw_data": merged_raw,
                "keywords": keywords,
                "keyword_details": keyword_details,
                "review_keywords": review_keywords,
                "review_count": rk_total if rk_total > 0 else None,
                "waiting_prediction": waiting_prediction,
            }
        )

    logger.info(
        "Fetched %s bakeries from BigQuery snapshot only | batch_id=%s",
        len(final_data),
        target_batch_id,
    )
    return final_data


# =========================================================
# Debug / stats
# =========================================================

def log_row_field_stats(rows: List[Dict[str, Any]], label: str) -> None:
    total = len(rows)
    if total <= 0:
        logger.info("[%s] no rows", label)
        return

    with_keywords = 0
    with_keyword_details = 0
    with_final_keywords = 0
    with_keyword_stats = 0
    with_review_keywords = 0
    with_waiting_prediction = 0

    samples = []

    for row in rows:
        keywords = row.get("keywords") if isinstance(row.get("keywords"), list) else []
        keyword_details = row.get("keyword_details") if isinstance(row.get("keyword_details"), dict) else {}
        final_keywords = keyword_details.get("final_keywords") if isinstance(keyword_details.get("final_keywords"), list) else []
        keyword_stats = keyword_details.get("keyword_stats") if isinstance(keyword_details.get("keyword_stats"), dict) else {}
        review_keywords = row.get("review_keywords") if isinstance(row.get("review_keywords"), list) else []
        waiting_prediction = row.get("waiting_prediction") if isinstance(row.get("waiting_prediction"), dict) else {}

        if keywords:
            with_keywords += 1
        if keyword_details:
            with_keyword_details += 1
        if final_keywords:
            with_final_keywords += 1
        if keyword_stats:
            with_keyword_stats += 1
        if review_keywords:
            with_review_keywords += 1
        if waiting_prediction:
            with_waiting_prediction += 1

        if len(samples) < 5:
            samples.append(
                {
                    "bakery_id": row.get("bakery_id"),
                    "name": row.get("place_name"),
                    "keywords_count": len(keywords),
                    "final_keywords_count": len(final_keywords),
                    "keyword_stats_count": len(keyword_stats),
                    "review_keywords_count": len(review_keywords),
                    "waiting_prediction_keys": list(waiting_prediction.keys())[:5] if isinstance(waiting_prediction, dict) else [],
                }
            )

    logger.info(
        "[%s] rows=%s | keywords=%s | keyword_details=%s | final_keywords=%s | keyword_stats=%s | review_keywords=%s | waiting_prediction=%s",
        label,
        total,
        with_keywords,
        with_keyword_details,
        with_final_keywords,
        with_keyword_stats,
        with_review_keywords,
        with_waiting_prediction,
    )
    logger.info("[%s] sample=%s", label, samples)


def log_vector_item_stats(items: List[Dict[str, Any]], batch_id: str) -> None:
    samples = []

    for item in items[:5]:
        meta = item.get("metadata", {}) if isinstance(item.get("metadata"), dict) else {}
        kd = meta.get("keyword_details", {}) if isinstance(meta.get("keyword_details"), dict) else {}
        samples.append(
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "keywords_count": len(meta.get("keywords", []) or []),
                "final_keywords_count": len(kd.get("final_keywords", []) or []),
                "keyword_stats_count": len(kd.get("keyword_stats", {}) or {}),
                "review_keywords_count": len(meta.get("review_keywords", []) or []),
                "document": _truncate_text(item.get("document", ""), 200),
            }
        )

    logger.info("[VectorItemStats] batch_id=%s | total=%d", batch_id, len(items))
    logger.info("[VectorItemStats] sample=%s", samples)


# =========================================================
# Vector document transform
# =========================================================

def convert_row_to_vectordb_doc(
    row: Dict[str, Any],
    fallback_batch_id: Optional[str],
) -> Dict[str, Any]:
    raw = row.get("raw_data") if isinstance(row.get("raw_data"), dict) else {}

    bakery_id = _safe_str(row.get("bakery_id"))
    place_name = _safe_str(row.get("place_name"))
    batch_id = _safe_str(row.get("batch_id")) or _safe_str(fallback_batch_id)

    category = _safe_str(row.get("category")) or _safe_str(raw.get("category"))
    district = _safe_str(row.get("district")) or _safe_str(raw.get("district"))
    road_address = _safe_str(row.get("road_address")) or _safe_str(raw.get("road_address"))
    jibun_address = _safe_str(row.get("jibun_address")) or _safe_str(raw.get("jibun_address"))
    phone = _safe_str(row.get("phone")) or _safe_str(raw.get("phone"))
    slug = _safe_str(row.get("slug")) or _safe_str(raw.get("slug"))

    latitude = row.get("latitude")
    longitude = row.get("longitude")
    address = road_address or jibun_address

    keywords = row.get("keywords") if isinstance(row.get("keywords"), list) else []
    keywords = _dedupe_keep_order([_safe_str(x) for x in keywords if _safe_str(x)])

    keyword_details = row.get("keyword_details") if isinstance(row.get("keyword_details"), dict) else {}
    review_keywords = row.get("review_keywords") if isinstance(row.get("review_keywords"), list) else []
    waiting_prediction = row.get("waiting_prediction") if isinstance(row.get("waiting_prediction"), dict) else {}

    rating = _extract_rating(row, raw)

    final_keywords = keyword_details.get("final_keywords") if isinstance(keyword_details.get("final_keywords"), list) else []
    keyword_text = ", ".join(_take_non_empty(keywords, limit=20))
    final_keyword_text = ", ".join(_take_non_empty(final_keywords, limit=20))
    review_keyword_text = ", ".join(
        [
            f"{rk.get('keyword')}:{rk.get('count', 0)}"
            for rk in review_keywords
            if isinstance(rk, dict) and _safe_str(rk.get("keyword"))
        ]
    )

    document_lines = [
        f"빵집 이름: {place_name}",
        f"카테고리: {category}" if category else "",
        f"주소: {address}" if address else "",
        f"지역구: {district}" if district else "",
        f"평점: {rating}" if rating is not None else "",
        f"키워드: {keyword_text}" if keyword_text else "",
        f"최종 키워드: {final_keyword_text}" if final_keyword_text else "",
        f"리뷰 키워드: {review_keyword_text}" if review_keyword_text else "",
    ]
    document = "\n".join([line for line in document_lines if line]).strip()

    item: Dict[str, Any] = {
        "id": bakery_id,
        "bakery_id": bakery_id,
        "batch_id": batch_id,
        "name": place_name,
        "region": None,
        "district": district,
        "dong": None,
        "address": address,
        "latitude": latitude,
        "longitude": longitude,
        "document": document,
        "metadata": {
            "source": "bigquery_snapshot",
            "bakery_id": bakery_id,
            "batch_id": batch_id,
            "name": place_name,
            "category": category,
            "district": district,
            "address": address,
            "road_address": road_address,
            "jibun_address": jibun_address,
            "phone": phone,
            "slug": slug,
            "latitude": latitude,
            "longitude": longitude,
            "float_rate": row.get("float_rate"),
            "text_rate": row.get("text_rate"),
            "rating": rating,
            "keywords": keywords,
            "keyword_details": keyword_details,
            "review_keywords": review_keywords,
            "review_count": row.get("review_count") or 0,
            "waiting_prediction": waiting_prediction,
            "snapped_at": str(row.get("snapped_at") or ""),
        },
    }

    return item


# =========================================================
# Main sync
# =========================================================

def sync_bakery_snapshot_to_vectordb(rag) -> SyncResult:
    if rag is None:
        raise RuntimeError("rag 인스턴스가 필요합니다.")

    client = get_bigquery_client()
    project_id = get_bq_project_id()
    dataset = get_bq_dataset()
    review_table = get_bq_review_table()
    _ = get_bq_meta_table()

    latest_batch_limit = _env_int("BQ_SYNC_BATCH_LIMIT", 1)
    skip_if_batch_match = _bool_env("STARTUP_VECTOR_SYNC_SKIP_IF_BATCH_MATCH", False)

    latest_batch_ids = fetch_latest_batch_ids(
        client=client,
        project_id=project_id,
        dataset=dataset,
        review_table=review_table,
        limit=latest_batch_limit,
    )

    if not latest_batch_ids:
        return SyncResult(
            fetched_rows=0,
            uploaded_count=0,
            pgvector_upserted_count=0,
            batch_id=None,
            collection_name=getattr(rag, "collection_name", "bakery_collection"),
            skipped=True,
            skip_reason="bakery_snapshot에서 pg_sync 최신 batch_id를 찾지 못했습니다.",
        )

    latest_batch_id = latest_batch_ids[0]

    latest_pgvector_batch_id: Optional[str] = None
    try:
        latest_pgvector_batch_id = rag.vector_store.fetch_latest_batch_id()
    except Exception:
        logger.exception("failed to fetch latest pgvector batch id inside sync")

    logger.info(
        "vector sync batch check | latest_snapshot_pg_sync_batch_id=%s | latest_pgvector_batch_id=%s",
        latest_batch_id,
        latest_pgvector_batch_id,
    )

    if skip_if_batch_match and latest_pgvector_batch_id and latest_pgvector_batch_id == latest_batch_id:
        return SyncResult(
            fetched_rows=0,
            uploaded_count=0,
            pgvector_upserted_count=0,
            batch_id=latest_batch_id,
            collection_name=getattr(rag, "collection_name", "bakery_collection"),
            skipped=True,
            skip_reason="latest pg_sync batch_id already loaded in pgvector; sync skipped",
        )

    bq_view = _env_str("BQ_VECTOR_VIEW", "view_for_vector")
    rows = fetch_view_for_vector_rows(
        client=client,
        project_id=project_id,
        dataset=dataset,
        view_name=bq_view,
    )

    if not rows:
        logger.warning(
            "fetch_view_for_vector_rows returned empty, falling back to fetch_bakery_snapshot_rows"
        )
        rows = fetch_bakery_snapshot_rows(
            client=client,
            project_id=project_id,
            dataset=dataset,
            batch_ids=[latest_batch_id],
        )

    if not rows:
        return SyncResult(
            fetched_rows=0,
            uploaded_count=0,
            pgvector_upserted_count=0,
            batch_id=latest_batch_id,
            collection_name=getattr(rag, "collection_name", "bakery_collection"),
            skipped=True,
            skip_reason="view_for_vector 및 snapshot 조회 결과가 모두 비어 있습니다.",
        )

    log_row_field_stats(rows, "SnapshotFieldStats")

    items: List[Dict[str, Any]] = [
        convert_row_to_vectordb_doc(row=row, fallback_batch_id=latest_batch_id)
        for row in rows
    ]

    log_vector_item_stats(items, latest_batch_id)

    deleted_count = rag.vector_store.delete_all_documents()
    logger.info(
        "vector store cleared before full refresh | deleted_count=%s | new_batch_id=%s",
        deleted_count,
        latest_batch_id,
    )

    logger.info(
        "upserting documents to vector store | rows=%s | batch_id=%s | collection=%s",
        len(items),
        latest_batch_id,
        getattr(rag, "collection_name", "bakery_collection"),
    )

    uploaded_count = rag.upsert_documents(items)

    try:
        rag.reload_bakeries_from_source(force=True)
    except Exception:
        logger.exception("failed to reload bakery cache after sync")

    return SyncResult(
        fetched_rows=len(rows),
        uploaded_count=int(uploaded_count),
        pgvector_upserted_count=int(uploaded_count),
        batch_id=latest_batch_id,
        collection_name=getattr(rag, "collection_name", "bakery_collection"),
        skipped=False,
        skip_reason=None,
    )


# =========================================================
# CLI entry
# =========================================================

def main() -> None:
    from bakery_rag_chatbot import BakeryExpertRAG

    logger.info("===== BigQuery Snapshot → VectorDB sync start =====")

    rag = BakeryExpertRAG(
        base_keywords_path=os.getenv("BASE_KEYWORDS_PATH"),
        vectordb_path=os.getenv("VECTORDB_PATH", "./bakery_vectordb_tuned"),
        collection_name=os.getenv("PGVECTOR_TABLE", "bakery_embedding"),
    )

    result = sync_bakery_snapshot_to_vectordb(rag=rag)

    logger.info("===== BigQuery Snapshot → VectorDB sync finished =====")
    logger.info(
        "result | fetched_rows=%s | uploaded_count=%s | pgvector_upserted_count=%s | batch_id=%s | skipped=%s | reason=%s",
        result.fetched_rows,
        result.uploaded_count,
        result.pgvector_upserted_count,
        result.batch_id,
        result.skipped,
        result.skip_reason,
    )


if __name__ == "__main__":
    logging.basicConfig(
        level=getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    main()