# -*- coding: utf-8 -*-
from __future__ import annotations

import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Iterable, Dict, Any, List, Optional

from google.cloud import storage
from google.oauth2 import service_account


KST = timezone(timedelta(hours=9))


def today_yyyymmdd_kst() -> str:
    return datetime.now(KST).strftime("%Y%m%d")


def ensure_jsonl_serializable(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    safe_rows: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError(f"row는 dict여야 합니다. 현재 타입: {type(row)}")
        safe_rows.append(row)
    return safe_rows


def build_ai_results_blob_path(
    model_type: str,
    dt: Optional[str] = None,
    filename: str = "results.jsonl",
) -> str:
    allowed = {"text_rate", "wating", "keywords"}
    if model_type not in allowed:
        raise ValueError(f"지원하지 않는 model_type={model_type}. allowed={allowed}")

    dt = dt or today_yyyymmdd_kst()
    return f"ai_results/{model_type}/dt={dt}/{filename}"


def _build_storage_client(
    *,
    project_id: str,
    credential_path: str | None = None,
) -> storage.Client:
    if credential_path:
        cred_path = Path(credential_path)
        if not cred_path.exists():
            raise FileNotFoundError(f"GCP credential 파일이 없습니다: {cred_path}")

        credentials = service_account.Credentials.from_service_account_file(
            str(cred_path)
        )
        return storage.Client(project=project_id, credentials=credentials)

    return storage.Client(project=project_id)


def upload_jsonl_rows_to_gcs(
    *,
    project_id: str,
    bucket_name: str,
    blob_path: str,
    rows: Iterable[Dict[str, Any]],
    credential_path: str | None = None,
) -> str:
    rows = ensure_jsonl_serializable(rows)

    payload = "\n".join(
        json.dumps(row, ensure_ascii=False, separators=(",", ":"))
        for row in rows
    )

    client = _build_storage_client(
        project_id=project_id,
        credential_path=credential_path,
    )
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(blob_path)
    blob.upload_from_string(payload, content_type="application/jsonl")

    return f"gs://{bucket_name}/{blob_path}"


def load_jsonl(path: str | Path) -> List[Dict[str, Any]]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"JSONL 파일이 없습니다: {path}")

    rows: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows