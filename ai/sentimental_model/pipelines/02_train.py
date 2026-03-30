# -*- coding: utf-8 -*-
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import json
import subprocess
from datetime import datetime

from utils.bq_utils import load_config, get_bq_client, fetch_training_reviews_snapshot, fetch_recent_batch_ids
from utils.registry import register_model


def main():
    root = ROOT_DIR
    cfg = load_config(str(root / "configs" / "pipeline_config.json"))

    snapshot_dir = (root / "data" / "snapshots").resolve()
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    client = get_bq_client(
        project_id=cfg["project_id"],
        credential_path=cfg["credential_path"],
    )

    recent_batches = fetch_recent_batch_ids(client, limit=100)
    latest_batch = recent_batches[0] if recent_batches else None

    # 1. 학습용 데이터 추출
    df = fetch_training_reviews_snapshot(client)
    if df.empty:
        raise RuntimeError("학습용 리뷰 데이터가 비어 있습니다.")

    # 2. snapshot 저장
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    dataset_version = f"train_snapshot_{ts}"
    snapshot_path = snapshot_dir / f"{dataset_version}.jsonl"

    df.to_json(snapshot_path, orient="records", lines=True, force_ascii=False)
    print(f"✅ 학습용 snapshot 저장 완료: {snapshot_path}")

    # 3. model output dir
    model_version = f"sentiment_{ts}"
    model_output_dir = (root / "models" / "artifacts" / model_version).resolve()
    model_output_dir.mkdir(parents=True, exist_ok=True)

    model_script = (root / "models" / "model4.py").resolve()
    if not model_script.exists():
        raise FileNotFoundError(f"model4.py 파일이 없습니다: {model_script}")

    # 4. 학습 실행
    cmd = [
        "python", str(model_script),
        "--mode", "train",
        "--data_path", str(snapshot_path),
        "--model_name", cfg["training"]["model_name"],
        "--output_dir", str(model_output_dir),
        "--epochs", str(cfg["training"]["epochs"]),
        "--batch_size", str(cfg["training"]["batch_size"]),
        "--max_length", str(cfg["training"]["max_length"]),
        "--lr", str(cfg["training"]["lr"]),
        "--reset_output_dir",
    ]

    print("🚀 모델 학습 시작...")
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)

    # 5. train meta 저장
    train_meta = {
        "model_version": model_version,
        "dataset_version": dataset_version,
        "snapshot_path": str(snapshot_path),
        "model_output_dir": str(model_output_dir),
        "latest_batch": latest_batch,
        "training_rows": len(df),
    }

    train_meta_path = model_output_dir / "train_meta.json"
    with open(train_meta_path, "w", encoding="utf-8") as f:
        json.dump(train_meta, f, ensure_ascii=False, indent=2)

    print(f"✅ 학습 완료: {model_output_dir}")

    # 6. 필수 산출물 확인
    valid_metrics_path = model_output_dir / "valid_metrics.json"
    test_metrics_path = model_output_dir / "test_metrics.json"
    best_model_dir = model_output_dir / "best_model"

    if not valid_metrics_path.exists():
        raise FileNotFoundError(f"valid_metrics.json이 없습니다: {valid_metrics_path}")
    if not test_metrics_path.exists():
        raise FileNotFoundError(f"test_metrics.json이 없습니다: {test_metrics_path}")
    if not best_model_dir.exists():
        raise FileNotFoundError(f"best_model 디렉토리가 없습니다: {best_model_dir}")

    # 7. candidate 등록
    register_model(
        db_path=cfg["paths"]["registry_db"],
        model_version=model_version,
        dataset_version=dataset_version,
        train_snapshot_path=str(snapshot_path),
        valid_metrics_json_path=str(valid_metrics_path),
        test_metrics_json_path=str(test_metrics_path),
        status="candidate",
    )

    print(f"✅ candidate 등록 완료: {model_version}")


if __name__ == "__main__":
    main()