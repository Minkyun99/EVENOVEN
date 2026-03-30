from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List


@dataclass
class GcpConfig:
    enabled: bool
    project_id: str
    gcs_bucket: str
    bq_dataset: str | None
    location: str
    gcs_prefix: str
    table_prefix: str

    @classmethod
    def from_env(cls) -> "GcpConfig":
        enabled = os.getenv("GCP_UPLOAD", "0") == "1"
        return cls(
            enabled=enabled,
            project_id=os.getenv("GCP_PROJECT_ID", ""),
            gcs_bucket=os.getenv("GCP_GCS_BUCKET", ""),
            bq_dataset=os.getenv("GCP_BQ_DATASET", "").strip() or None,
            location=os.getenv("GCP_LOCATION", "US"),
            gcs_prefix=os.getenv("GCP_GCS_PREFIX", "bakery-crawler").strip("/"),
            table_prefix=os.getenv("GCP_BQ_TABLE_PREFIX", "raw"),
        )

    def validate(self) -> None:
        if not self.enabled:
            return
        if not self.project_id:
            raise ValueError("GCP_PROJECT_ID is required when GCP_UPLOAD=1")
        if not self.gcs_bucket:
            raise ValueError("GCP_GCS_BUCKET is required when GCP_UPLOAD=1")


def _sanitize_table_name(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_]", "_", name)
    clean = re.sub(r"_+", "_", clean).strip("_")
    if not clean:
        clean = "raw_data"
    if clean[0].isdigit():
        clean = f"t_{clean}"
    return clean.lower()


def _jsonl_files(data_root: str, source: str, part: int, dt: str) -> List[Path]:
    base = Path(data_root) / "raw" / source / f"part={part}" / f"dt={dt}"
    if not base.exists():
        return []
    return sorted(p for p in base.glob("*.jsonl") if p.is_file() and p.stat().st_size > 0)


def _gcs_object_name(config: GcpConfig, source: str, part: int, dt: str, filename: str) -> str:
    prefix = f"{config.gcs_prefix}/raw/{source}/part={part}/dt={dt}"
    return f"{prefix}/{filename}"


def _is_delete_permission_error(exc: Exception) -> bool:
    text = str(exc).lower()
    if "storage.objects.delete" in text:
        return True
    if "does not have" in text and "delete" in text and "google cloud storage" in text:
        return True
    return False


def _fallback_filename(filename: str) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    stem, ext = os.path.splitext(filename)
    return f"{stem}__run={ts}{ext}"


def upload_run_outputs(
    config: GcpConfig,
    source: str,
    part: int,
    dt: str,
    data_root: str,
    logger: Any,
    storage_client: Any | None = None,
    bigquery_client: Any | None = None,
) -> list[dict[str, str]]:
    if not config.enabled:
        logger.info("gcp upload skipped (GCP_UPLOAD=0)")
        return []

    config.validate()
    files = _jsonl_files(data_root=data_root, source=source, part=part, dt=dt)
    if not files:
        logger.warning("gcp upload skipped: no jsonl outputs found for source=%s part=%s dt=%s", source, part, dt)
        return []

    if storage_client is None:
        from google.cloud import storage

        storage_client = storage.Client(project=config.project_id)
    bucket = storage_client.bucket(config.gcs_bucket)

    if config.bq_dataset and bigquery_client is None:
        from google.cloud import bigquery

        bigquery_client = bigquery.Client(project=config.project_id, location=config.location)

    if config.bq_dataset:
        dataset_id = f"{config.project_id}.{config.bq_dataset}"
        bigquery_client.create_dataset(dataset_id, exists_ok=True)

    results: list[dict[str, str]] = []
    for path in files:
        object_name = _gcs_object_name(config, source, part, dt, path.name)
        blob = bucket.blob(object_name)

        try:
            blob.upload_from_filename(str(path))
        except Exception as exc:
            if _is_delete_permission_error(exc):
                fallback_name = _fallback_filename(path.name)
                object_name = _gcs_object_name(config, source, part, dt, fallback_name)
                logger.warning(
                    "gcp overwrite blocked by missing delete permission; retrying with new object name file=%s object=%s",
                    path.name,
                    object_name,
                )
                blob = bucket.blob(object_name)
                blob.upload_from_filename(str(path))
            else:
                raise

        gcs_uri = f"gs://{config.gcs_bucket}/{object_name}"

        result: dict[str, str] = {
            "file": path.name,
            "gcs_uri": gcs_uri,
        }

        if config.bq_dataset:
            from google.cloud import bigquery

            stem = path.stem
            table_name = _sanitize_table_name(f"{config.table_prefix}_{source}_{stem}")
            table_id = f"{config.project_id}.{config.bq_dataset}.{table_name}"
            job_config = bigquery.LoadJobConfig(
                source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
                autodetect=True,
                write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
                create_disposition=bigquery.CreateDisposition.CREATE_IF_NEEDED,
                ignore_unknown_values=True,
            )
            job = bigquery_client.load_table_from_uri(gcs_uri, table_id, job_config=job_config)
            job.result()
            result["bq_table"] = table_id

        logger.info("gcp uploaded file=%s uri=%s", path.name, gcs_uri)
        results.append(result)

    return results
