# -*- coding: utf-8 -*-
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.bq_utils import load_config
from utils.registry import get_production_model
from utils.gcs_utils import (
    build_ai_results_blob_path,
    load_jsonl,
    upload_jsonl_rows_to_gcs,
    today_yyyymmdd_kst,
)


def main():
    root = ROOT_DIR
    cfg = load_config(str(root / "configs" / "pipeline_config.json"))

    prod = get_production_model(cfg["paths"]["registry_db"])
    if not prod:
        raise RuntimeError("production 모델이 없습니다.")

    infer_dir = (root / "data" / "inference_outputs").resolve()
    bakery_files = sorted(infer_dir.glob("bakery_text_rate_results_*.jsonl"), reverse=True)

    if not bakery_files:
        raise RuntimeError("업로드할 text_rate 결과 파일이 없습니다.")

    latest_bakery = bakery_files[0]
    results = load_jsonl(latest_bakery)

    if not results:
        raise RuntimeError(f"업로드할 결과 row가 없습니다: {latest_bakery}")

    gcs_cfg = cfg.get("gcs", {})

    project_id = gcs_cfg.get("project_id") or cfg.get("project_id") or "evenoven"
    bucket_name = gcs_cfg.get("bucket_name", "evenoven-crawler")
    dt = gcs_cfg.get("dt") or today_yyyymmdd_kst()
    credential_path = cfg.get("credential_path") or gcs_cfg.get("credential_path")

    blob_path = build_ai_results_blob_path(
        model_type="text_rate",
        dt=dt,
        filename="results.jsonl",
    )

    gcs_uri = upload_jsonl_rows_to_gcs(
        project_id=project_id,
        bucket_name=bucket_name,
        blob_path=blob_path,
        rows=results,
        credential_path=credential_path,
    )

    print("✅ text_rate 결과 GCS 업로드 완료")
    print(f" - local file : {latest_bakery}")
    print(f" - rows       : {len(results)}")
    print(f" - model      : {prod['model_version']}")
    print(f" - gcs uri    : {gcs_uri}")


if __name__ == "__main__":
    main()