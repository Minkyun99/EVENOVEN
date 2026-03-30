from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class GcpSeedSyncConfig:
    enabled: bool
    project_id: str
    gcs_bucket: str
    gcs_prefix: str
    use_merged_seed: bool

    @classmethod
    def from_env(cls) -> "GcpSeedSyncConfig":
        return cls(
            enabled=os.getenv("GCP_SYNC_PULL_SEED", "0") == "1",
            project_id=os.getenv("GCP_PROJECT_ID", "").strip(),
            gcs_bucket=os.getenv("GCP_GCS_BUCKET", "").strip(),
            gcs_prefix=os.getenv("GCP_GCS_PREFIX", "raw_data").strip("/"),
            use_merged_seed=os.getenv("GCP_SYNC_USE_MERGED_SEED", "1") == "1",
        )

    def validate(self) -> None:
        if not self.enabled:
            return
        if not self.project_id:
            raise ValueError("GCP_PROJECT_ID is required when GCP_SYNC_PULL_SEED=1")
        if not self.gcs_bucket:
            raise ValueError("GCP_GCS_BUCKET is required when GCP_SYNC_PULL_SEED=1")


def _latest_blob(bucket: Any, prefix: str, name_contains: str) -> Any | None:
    blobs = [
        b
        for b in bucket.list_blobs(prefix=prefix)
        if b.name.endswith(".jsonl") and ".backup_" not in b.name and name_contains in b.name
    ]
    if not blobs:
        return None
    return max(blobs, key=lambda b: b.updated or datetime.min.replace(tzinfo=timezone.utc))


def pull_latest_seed_from_gcs(config: GcpSeedSyncConfig, data_root: str, logger: Any) -> dict[str, Any]:
    if not config.enabled:
        return {"status": "skipped", "reason": "GCP_SYNC_PULL_SEED=0"}

    config.validate()

    from google.cloud import storage

    client = storage.Client(project=config.project_id)
    bucket = client.bucket(config.gcs_bucket)
    seed_prefix = f"{config.gcs_prefix}/trackb/seed/"

    merged_blob = _latest_blob(bucket, seed_prefix, "seed_places.merged")
    base_blob = _latest_blob(bucket, seed_prefix, "seed_places")
    chosen_blob = merged_blob if (config.use_merged_seed and merged_blob is not None) else base_blob

    if chosen_blob is None:
        logger.warning("seed sync skipped: no seed file found in gs://%s/%s", config.gcs_bucket, seed_prefix)
        return {"status": "skipped", "reason": "no seed blob found", "gcs_prefix": seed_prefix}

    target = Path(data_root) / "seed" / "seed_places.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".jsonl.tmp")
    chosen_blob.download_to_filename(str(tmp))
    tmp.replace(target)

    logger.info(
        "seed sync pulled seed from=gs://%s/%s to=%s",
        config.gcs_bucket,
        chosen_blob.name,
        target,
    )
    return {
        "status": "ok",
        "gcs_uri": f"gs://{config.gcs_bucket}/{chosen_blob.name}",
        "target": str(target),
    }
