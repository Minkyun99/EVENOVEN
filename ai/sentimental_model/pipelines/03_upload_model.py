# -*- coding: utf-8 -*-
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import json

from utils.bq_utils import load_config
from utils.registry import promote_model, get_conn


def main():
    root = ROOT_DIR
    cfg = load_config(str(root / "configs" / "pipeline_config.json"))

    # 가장 최근 candidate 조회
    conn = get_conn(cfg["paths"]["registry_db"])
    cur = conn.cursor()
    cur.execute("""
    SELECT model_version, dataset_version, train_snapshot_path,
           valid_metrics_json_path, test_metrics_json_path
    FROM model_registry
    WHERE status='candidate'
    ORDER BY created_at DESC
    LIMIT 1
    """)
    row = cur.fetchone()
    conn.close()

    if not row:
        print("ℹ️ 승격할 candidate 모델 없음")
        return

    model_version = row[0]
    dataset_version = row[1]
    train_snapshot_path = row[2]
    valid_metrics_json_path = row[3]
    test_metrics_json_path = row[4]

    model_dir = (root / "models" / "artifacts" / model_version).resolve()
    if not model_dir.exists():
        raise FileNotFoundError(f"candidate 모델 디렉토리가 없습니다: {model_dir}")

    best_model_dir = model_dir / "best_model"
    if not best_model_dir.exists():
        raise FileNotFoundError(f"best_model 디렉토리가 없습니다: {best_model_dir}")

    # GCS 업로드 없이 로컬 registry에서 바로 production 승격
    promote_model(cfg["paths"]["registry_db"], model_version)

    # 로컬 production 포인터 저장
    local_production_dir = (root / "data" / "production").resolve()
    local_production_dir.mkdir(parents=True, exist_ok=True)

    production_json = {
        "model_version": model_version,
        "dataset_version": dataset_version,
        "local_model_dir": str(model_dir),
        "local_best_model_dir": str(best_model_dir),
        "train_snapshot_path": train_snapshot_path,
        "valid_metrics_json_path": valid_metrics_json_path,
        "test_metrics_json_path": test_metrics_json_path,
    }

    production_path = local_production_dir / "current.json"
    with open(production_path, "w", encoding="utf-8") as f:
        json.dump(production_json, f, ensure_ascii=False, indent=2)

    print(f"✅ 로컬 production 승격 완료: {model_version}")
    print(f"✅ production pointer 저장: {production_path}")


if __name__ == "__main__":
    main()