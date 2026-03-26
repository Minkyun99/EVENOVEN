import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

from google.cloud import storage

logger = logging.getLogger("evenoven.ai.sync_bakery_snapshot_to_vectordb")


@dataclass
class VectorSyncResult:
    fetched_rows: int
    uploaded_count: int
    pgvector_upserted_count: int
    batch_id: Optional[str]
    collection_name: str
    skipped: bool = False
    skip_reason: Optional[str] = None


def _get_storage_client() -> storage.Client:
    credential_path = (
        os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        or os.getenv("GCP_CREDENTIALS_PATH")
        or os.getenv("CREDENTIAL_PATH")
    )

    if credential_path:
        credential_path = credential_path.strip()

    if credential_path and os.path.exists(credential_path):
        logger.info("GCS client init with service account file: %s", credential_path)
        return storage.Client.from_service_account_json(credential_path)

    logger.info("GCS client init with default credentials")
    return storage.Client()


def _get_bucket_and_blob_names() -> Tuple[str, str, Optional[str]]:
    bucket_name = os.getenv("GCS_BUCKET", "").strip()
    snapshot_blob_name = os.getenv("GCS_BAKERY_SNAPSHOT_BLOB", "").strip()
    latest_batch_blob_name = os.getenv("GCS_BAKERY_SNAPSHOT_LATEST_BATCH_BLOB", "").strip() or None

    if not bucket_name:
        raise RuntimeError("GCS_BUCKET 환경변수가 비어 있습니다.")
    if not snapshot_blob_name:
        raise RuntimeError("GCS_BAKERY_SNAPSHOT_BLOB 환경변수가 비어 있습니다.")

    return bucket_name, snapshot_blob_name, latest_batch_blob_name


def _blob_exists(bucket_name: str, blob_name: str) -> bool:
    try:
        client = _get_storage_client()
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(blob_name)
        exists = blob.exists(client)
        logger.debug("GCS blob exists check | gs://%s/%s | exists=%s", bucket_name, blob_name, exists)
        return exists
    except Exception:
        logger.warning(
            "failed to check GCS blob existence | gs://%s/%s",
            bucket_name,
            blob_name,
            exc_info=True,
        )
        return False


def _download_blob_text(bucket_name: str, blob_name: str) -> Optional[str]:
    try:
        client = _get_storage_client()
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(blob_name)

        if not blob.exists(client):
            logger.warning("GCS blob not found: gs://%s/%s", bucket_name, blob_name)
            return None

        return blob.download_as_text(encoding="utf-8")
    except Exception:
        logger.warning(
            "failed to download GCS blob | gs://%s/%s",
            bucket_name,
            blob_name,
            exc_info=True,
        )
        return None


def _extract_batch_id_from_record(record: Dict[str, Any]) -> Optional[str]:
    candidates = [
        record.get("batch_id"),
        record.get("batchId"),
    ]

    metadata = record.get("metadata")
    if isinstance(metadata, dict):
        candidates.extend(
            [
                metadata.get("batch_id"),
                metadata.get("batchId"),
            ]
        )

    for value in candidates:
        if value is None:
            continue
        value = str(value).strip()
        if value:
            return value

    return None


def _iter_jsonl_records(text: str) -> Iterable[Dict[str, Any]]:
    for idx, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue

        try:
            obj = json.loads(line)
        except Exception as e:
            raise ValueError(f"JSONL 파싱 실패 (line={idx}): {e}") from e

        if not isinstance(obj, dict):
            continue

        yield obj


def fetch_latest_bakery_snapshot_batch_id() -> Optional[str]:
    bucket_name, snapshot_blob_name, latest_batch_blob_name = _get_bucket_and_blob_names()

    if latest_batch_blob_name:
        try:
            if _blob_exists(bucket_name, latest_batch_blob_name):
                text = _download_blob_text(bucket_name, latest_batch_blob_name)
                text = (text or "").strip()
                if text:
                    logger.info(
                        "latest batch id loaded from manifest | gs://%s/%s | batch_id=%s",
                        bucket_name,
                        latest_batch_blob_name,
                        text,
                    )
                    return text
                logger.warning(
                    "latest batch manifest is empty | gs://%s/%s",
                    bucket_name,
                    latest_batch_blob_name,
                )
            else:
                logger.warning(
                    "latest batch manifest not found | gs://%s/%s",
                    bucket_name,
                    latest_batch_blob_name,
                )
        except Exception:
            logger.warning("failed to read latest batch manifest", exc_info=True)

    text = _download_blob_text(bucket_name, snapshot_blob_name)
    if not text:
        logger.warning(
            "snapshot blob missing or empty while fetching latest batch id | gs://%s/%s",
            bucket_name,
            snapshot_blob_name,
        )
        return None

    try:
        for record in _iter_jsonl_records(text):
            batch_id = _extract_batch_id_from_record(record)
            if batch_id:
                logger.info(
                    "latest batch id inferred from snapshot | gs://%s/%s | batch_id=%s",
                    bucket_name,
                    snapshot_blob_name,
                    batch_id,
                )
                return batch_id
    except Exception:
        logger.warning(
            "failed to parse snapshot while inferring latest batch id | gs://%s/%s",
            bucket_name,
            snapshot_blob_name,
            exc_info=True,
        )
        return None

    logger.warning(
        "batch_id not found in snapshot | gs://%s/%s",
        bucket_name,
        snapshot_blob_name,
    )
    return None


def _normalize_metadata(record: Dict[str, Any]) -> Dict[str, Any]:
    metadata = record.get("metadata")
    if isinstance(metadata, dict):
        meta = dict(metadata)
    else:
        meta = {}

    passthrough_keys = [
        "bakery_id",
        "batch_id",
        "name",
        "region",
        "district",
        "dong",
        "address",
        "latitude",
        "longitude",
    ]

    for key in passthrough_keys:
        if key in record and key not in meta:
            meta[key] = record.get(key)

    if "batch_id" not in meta:
        batch_id = _extract_batch_id_from_record(record)
        if batch_id:
            meta["batch_id"] = batch_id

    if "bakery_id" not in meta:
        bakery_id = record.get("bakery_id") or record.get("bakeryId") or record.get("id")
        if bakery_id is not None:
            meta["bakery_id"] = bakery_id

    if "name" not in meta:
        for key in ["name", "bakery_name", "slug", "slug_en", "slug_ko"]:
            value = record.get(key)
            if value:
                meta["name"] = value
                break

    return meta


def _normalize_document(record: Dict[str, Any]) -> str:
    if record.get("document"):
        return str(record["document"])

    return json.dumps(record, ensure_ascii=False)


def _normalize_item(record: Dict[str, Any]) -> Dict[str, Any]:
    record_id = record.get("id") or record.get("_id") or record.get("bakery_id") or record.get("bakeryId")
    if record_id is None:
        raise ValueError("snapshot record에 id/bakery_id가 없습니다.")

    metadata = _normalize_metadata(record)
    document = _normalize_document(record)

    return {
        "id": str(record_id),
        "document": document,
        "metadata": metadata,
    }


def _load_snapshot_items_from_gcs() -> Tuple[List[Dict[str, Any]], Optional[str]]:
    bucket_name, snapshot_blob_name, _ = _get_bucket_and_blob_names()
    text = _download_blob_text(bucket_name, snapshot_blob_name)

    if not text:
        logger.warning(
            "snapshot blob missing or empty | gs://%s/%s",
            bucket_name,
            snapshot_blob_name,
        )
        return [], None

    items: List[Dict[str, Any]] = []
    inferred_batch_id: Optional[str] = None

    for record in _iter_jsonl_records(text):
        if inferred_batch_id is None:
            inferred_batch_id = _extract_batch_id_from_record(record)

        try:
            item = _normalize_item(record)
            items.append(item)
        except Exception:
            logger.warning("invalid snapshot record skipped", exc_info=True)

    deduped: Dict[str, Dict[str, Any]] = {}
    for item in items:
        deduped[item["id"]] = item

    final_items = list(deduped.values())

    logger.info(
        "snapshot loaded from gcs | bucket=%s | blob=%s | rows=%s | deduped=%s | batch_id=%s",
        bucket_name,
        snapshot_blob_name,
        len(items),
        len(final_items),
        inferred_batch_id,
    )

    return final_items, inferred_batch_id


def sync_bakery_snapshot_to_vectordb(rag) -> VectorSyncResult:
    if rag is None:
        raise RuntimeError("rag 객체가 없습니다.")

    collection_name = getattr(rag, "collection_name", "bakery_collection")

    latest_gcs_batch_id: Optional[str] = None
    latest_pgvector_batch_id: Optional[str] = None

    try:
        latest_gcs_batch_id = fetch_latest_bakery_snapshot_batch_id()
    except Exception:
        logger.warning("failed to fetch latest gcs batch id", exc_info=True)

    try:
        latest_pgvector_batch_id = rag.vector_store.fetch_latest_batch_id()
    except Exception:
        logger.warning("failed to fetch latest pgvector batch id", exc_info=True)

    logger.info(
        "vector sync precheck | latest_gcs_batch_id=%s | latest_pgvector_batch_id=%s",
        latest_gcs_batch_id,
        latest_pgvector_batch_id,
    )

    if latest_gcs_batch_id and latest_pgvector_batch_id and latest_gcs_batch_id == latest_pgvector_batch_id:
        logger.info("vector sync skipped because batch_id matches: %s", latest_gcs_batch_id)
        return VectorSyncResult(
            fetched_rows=0,
            uploaded_count=0,
            pgvector_upserted_count=0,
            batch_id=latest_gcs_batch_id,
            collection_name=collection_name,
            skipped=True,
            skip_reason="latest batch_id matches pgvector",
        )

    items, inferred_batch_id = _load_snapshot_items_from_gcs()
    batch_id = latest_gcs_batch_id or inferred_batch_id

    if not items:
        logger.warning("snapshot is empty or unavailable. startup sync skipped.")
        return VectorSyncResult(
            fetched_rows=0,
            uploaded_count=0,
            pgvector_upserted_count=0,
            batch_id=batch_id,
            collection_name=collection_name,
            skipped=True,
            skip_reason="snapshot missing or empty",
        )

    uploaded_count = rag.upsert_documents(items)

    logger.info(
        "bakery snapshot sync completed | fetched_rows=%s | uploaded_count=%s | batch_id=%s",
        len(items),
        uploaded_count,
        batch_id,
    )

    return VectorSyncResult(
        fetched_rows=len(items),
        uploaded_count=uploaded_count,
        pgvector_upserted_count=uploaded_count,
        batch_id=batch_id,
        collection_name=collection_name,
        skipped=False,
        skip_reason=None,
    )