# utils/gcs_uploader.py
from __future__ import annotations

import json
from datetime import datetime
from typing import Iterable, Dict, Any, List, Optional

from google.cloud import storage


def upload_jsonl_rows(
    *,
    project_id: str,
    bucket_name: str,
    task_name: str,   # "keywords" | "text_rate" | "wating"
    rows: Iterable[Dict[str, Any]],
    date_str: Optional[str] = None,
) -> str:
    if date_str is None:
        date_str = datetime.now().strftime("%Y%m%d")

    rows_list: List[Dict[str, Any]] = list(rows)
    blob_path = f"ai_results/{task_name}/dt={date_str}/results.jsonl"

    client = storage.Client(project=project_id)
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(blob_path)

    payload = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows_list)
    blob.upload_from_string(payload, content_type="application/jsonl")

    return f"gs://{bucket_name}/{blob_path}"