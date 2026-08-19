# -*- coding: utf-8 -*-
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import json
import subprocess
from datetime import datetime

from utils.bq_utils import (
    load_config,
    get_bq_client,
    fetch_training_reviews_snapshot,
    fetch_recent_batch_ids,
)
from utils.registry import register_model


# =========================================================
# JSON 유틸
# =========================================================

def load_json(path: Path) -> dict:
    if not path.exists():
        return {}

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, dict):
            return data

        return {}

    except Exception as e:
        raise RuntimeError(
            f"JSON 로드 실패: {path} | error={e}"
        )


def safe_float(value):
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


# =========================================================
# Metric 검증
# =========================================================

def validate_candidate_metrics(metrics: dict):
    """
    03_upload_model.py에서 사용할 핵심 metric 검증.

    Primary
    - mae

    Guardrail
    - low_score_f1
    """

    mae = safe_float(metrics.get("mae"))
    low_score_f1 = safe_float(metrics.get("low_score_f1"))

    if mae is None:
        raise RuntimeError(
            "Candidate test_metrics.json에 "
            "'mae' 값이 없습니다."
        )

    if low_score_f1 is None:
        print(
            "⚠️ Candidate test_metrics.json에 "
            "'low_score_f1' 값이 없습니다."
        )
        print(
            "⚠️ 승격 단계에서는 MAE 기준만 "
            "사용될 수 있습니다."
        )

    return {
        "mae": mae,
        "low_score_f1": low_score_f1,
        "rmse": safe_float(metrics.get("rmse")),
        "macro_f1_1to5": safe_float(
            metrics.get("macro_f1_1to5")
        ),
        "qwk_1to5": safe_float(
            metrics.get("qwk_1to5")
        ),
        "within_0.5": safe_float(
            metrics.get("within_0.5")
        ),
        "within_1.0": safe_float(
            metrics.get("within_1.0")
        ),
        "low_score_precision": safe_float(
            metrics.get("low_score_precision")
        ),
        "low_score_recall": safe_float(
            metrics.get("low_score_recall")
        ),
        "low_score_auc": safe_float(
            metrics.get("low_score_auc")
        ),
    }


# =========================================================
# Main
# =========================================================

def main():
    root = ROOT_DIR

    cfg = load_config(
        str(root / "configs" / "pipeline_config.json")
    )

    snapshot_dir = (
        root / "data" / "snapshots"
    ).resolve()

    snapshot_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    # =====================================================
    # 1. BigQuery 연결
    # =====================================================

    client = get_bq_client(
        project_id=cfg["project_id"],
        credential_path=cfg["credential_path"],
    )

    recent_batches = fetch_recent_batch_ids(
        client,
        limit=100,
    )

    latest_batch = (
        recent_batches[0]
        if recent_batches
        else None
    )

    print("\n========================================")
    print("📦 Training Snapshot")
    print("========================================")
    print(f"latest_batch={latest_batch}")

    # =====================================================
    # 2. 학습 데이터 Snapshot 추출
    # =====================================================

    df = fetch_training_reviews_snapshot(client)

    if df.empty:
        raise RuntimeError(
            "학습용 리뷰 데이터가 비어 있습니다."
        )

    ts = datetime.utcnow().strftime(
        "%Y%m%d_%H%M%S"
    )

    dataset_version = (
        f"train_snapshot_{ts}"
    )

    snapshot_path = (
        snapshot_dir
        / f"{dataset_version}.jsonl"
    )

    df.to_json(
        snapshot_path,
        orient="records",
        lines=True,
        force_ascii=False,
    )

    print(
        f"✅ 학습용 snapshot 저장 완료: "
        f"{snapshot_path}"
    )

    print(
        f"✅ 학습 데이터 수: "
        f"{len(df)}"
    )

    # =====================================================
    # 3. Candidate Model Version 생성
    # =====================================================

    model_version = (
        f"sentiment_{ts}"
    )

    model_output_dir = (
        root
        / "models"
        / "artifacts"
        / model_version
    ).resolve()

    model_output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    model_script = (
        root
        / "models"
        / "model4.py"
    ).resolve()

    if not model_script.exists():
        raise FileNotFoundError(
            f"model4.py 파일이 없습니다: "
            f"{model_script}"
        )

    # =====================================================
    # 4. Candidate 학습
    # =====================================================

    cmd = [
        "python",
        str(model_script),

        "--mode",
        "train",

        "--data_path",
        str(snapshot_path),

        "--model_name",
        cfg["training"]["model_name"],

        "--output_dir",
        str(model_output_dir),

        "--epochs",
        str(cfg["training"]["epochs"]),

        "--batch_size",
        str(cfg["training"]["batch_size"]),

        "--max_length",
        str(cfg["training"]["max_length"]),

        "--lr",
        str(cfg["training"]["lr"]),

        "--reset_output_dir",
    ]

    print("\n========================================")
    print("🚀 Candidate Model Training")
    print("========================================")

    print(" ".join(cmd))

    subprocess.run(
        cmd,
        check=True,
    )

    print(
        f"\n✅ 학습 완료: "
        f"{model_output_dir}"
    )

    # =====================================================
    # 5. 필수 산출물 확인
    # =====================================================

    valid_metrics_path = (
        model_output_dir
        / "valid_metrics.json"
    )

    test_metrics_path = (
        model_output_dir
        / "test_metrics.json"
    )

    best_model_dir = (
        model_output_dir
        / "best_model"
    )

    if not valid_metrics_path.exists():
        raise FileNotFoundError(
            f"valid_metrics.json이 없습니다: "
            f"{valid_metrics_path}"
        )

    if not test_metrics_path.exists():
        raise FileNotFoundError(
            f"test_metrics.json이 없습니다: "
            f"{test_metrics_path}"
        )

    if not best_model_dir.exists():
        raise FileNotFoundError(
            f"best_model 디렉토리가 없습니다: "
            f"{best_model_dir}"
        )

    # =====================================================
    # 6. Candidate Metric 로드
    # =====================================================

    valid_metrics = load_json(
        valid_metrics_path
    )

    test_metrics = load_json(
        test_metrics_path
    )

    candidate_metrics = (
        validate_candidate_metrics(
            test_metrics
        )
    )

    print("\n========================================")
    print("📊 Candidate Test Metrics")
    print("========================================")

    for key, value in candidate_metrics.items():

        if value is not None:
            print(
                f" - {key}: "
                f"{value:.6f}"
            )

    # =====================================================
    # 7. Train Meta 저장
    # =====================================================

    train_meta = {
        "model_version": model_version,
        "dataset_version": dataset_version,

        "snapshot_path": str(
            snapshot_path
        ),

        "model_output_dir": str(
            model_output_dir
        ),

        "best_model_dir": str(
            best_model_dir
        ),

        "latest_batch": latest_batch,

        "training_rows": int(
            len(df)
        ),

        # 성능 정보
        "valid_metrics_path": str(
            valid_metrics_path
        ),

        "test_metrics_path": str(
            test_metrics_path
        ),

        "candidate_metrics": (
            candidate_metrics
        ),

        # 승격 시 핵심 지표
        "promotion_metrics": {
            "primary": {
                "name": "mae",
                "value": (
                    candidate_metrics["mae"]
                ),
                "direction": "lower_is_better",
            },

            "guardrail": {
                "name": "low_score_f1",
                "value": (
                    candidate_metrics[
                        "low_score_f1"
                    ]
                ),
                "direction": "higher_is_better",
            },
        },
    }

    train_meta_path = (
        model_output_dir
        / "train_meta.json"
    )

    with open(
        train_meta_path,
        "w",
        encoding="utf-8",
    ) as f:
        json.dump(
            train_meta,
            f,
            ensure_ascii=False,
            indent=2,
        )

    print(
        f"\n✅ train_meta 저장: "
        f"{train_meta_path}"
    )

    # =====================================================
    # 8. Candidate Registry 등록
    # =====================================================

    register_model(
        db_path=cfg["paths"]["registry_db"],

        model_version=model_version,

        dataset_version=dataset_version,

        train_snapshot_path=str(
            snapshot_path
        ),

        valid_metrics_json_path=str(
            valid_metrics_path
        ),

        test_metrics_json_path=str(
            test_metrics_path
        ),

        status="candidate",
    )

    print("\n========================================")
    print("🆕 Candidate Registration")
    print("========================================")

    print(
        f"✅ candidate 등록 완료: "
        f"{model_version}"
    )

    print(
        f"✅ MAE: "
        f"{candidate_metrics['mae']:.6f}"
    )

    if (
        candidate_metrics[
            "low_score_f1"
        ]
        is not None
    ):
        print(
            f"✅ Low-score F1: "
            f"{candidate_metrics['low_score_f1']:.6f}"
        )

    print(
        "\n📌 다음 단계:"
        " 03_upload_model.py에서 "
        "현재 Production 모델과 성능 비교"
    )


if __name__ == "__main__":
    main()
