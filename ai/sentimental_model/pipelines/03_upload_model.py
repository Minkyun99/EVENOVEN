# -*- coding: utf-8 -*-
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import json

from utils.bq_utils import load_config
from utils.registry import promote_model, get_conn


# =========================================================
# 승격 기준
# =========================================================

# Candidate의 저평점 F1이 기존 Production보다
# 최대 이 정도까지만 하락하는 것을 허용
MAX_LOW_SCORE_F1_DROP = 0.02

# MAE가 기존 모델보다 아주 미세하게 높아지는 것을
# 허용하고 싶다면 값을 조절
# 기본값 0.0 = 기존보다 같거나 좋아야 함
MAX_MAE_INCREASE = 0.0


# =========================================================
# JSON 유틸
# =========================================================

def load_json(path: str) -> dict:
    if not path:
        return {}

    p = Path(path)

    if not p.exists():
        print(f"⚠️ metrics 파일 없음: {p}")
        return {}

    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            return {}

        return data

    except Exception as e:
        print(f"⚠️ metrics 로드 실패: {p}")
        print(f"   error={e}")
        return {}


def safe_float(value):
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


# =========================================================
# Registry 조회
# =========================================================

def get_latest_candidate(db_path: str):
    """
    가장 최근 candidate 모델 조회
    """
    conn = get_conn(db_path)

    try:
        cur = conn.cursor()

        cur.execute("""
        SELECT
            model_version,
            dataset_version,
            train_snapshot_path,
            valid_metrics_json_path,
            test_metrics_json_path
        FROM model_registry
        WHERE status='candidate'
        ORDER BY created_at DESC
        LIMIT 1
        """)

        return cur.fetchone()

    finally:
        conn.close()


def get_current_production(db_path: str):
    """
    현재 production 모델 조회
    """
    conn = get_conn(db_path)

    try:
        cur = conn.cursor()

        cur.execute("""
        SELECT
            model_version,
            dataset_version,
            train_snapshot_path,
            valid_metrics_json_path,
            test_metrics_json_path
        FROM model_registry
        WHERE status='production'
        ORDER BY created_at DESC
        LIMIT 1
        """)

        return cur.fetchone()

    finally:
        conn.close()


# =========================================================
# 성능 출력
# =========================================================

def print_metrics(title: str, metrics: dict):
    print(f"\n📊 {title}")

    keys = [
        "mae",
        "rmse",
        "macro_f1_1to5",
        "qwk_1to5",
        "within_0.5",
        "within_1.0",
        "low_score_acc",
        "low_score_precision",
        "low_score_recall",
        "low_score_f1",
        "low_score_auc",
    ]

    for key in keys:
        if key in metrics:
            value = safe_float(metrics.get(key))

            if value is not None:
                print(f" - {key}: {value:.6f}")


# =========================================================
# 승격 판단
# =========================================================

def decide_promotion(
    candidate_metrics: dict,
    production_metrics: dict,
):
    """
    감정분석 모델 승격 기준

    Primary:
        Candidate MAE <= Production MAE + 허용치

    Guardrail:
        Candidate low_score_f1 >=
        Production low_score_f1 - 허용치
    """

    reasons = []

    candidate_mae = safe_float(candidate_metrics.get("mae"))
    production_mae = safe_float(production_metrics.get("mae"))

    candidate_low_f1 = safe_float(
        candidate_metrics.get("low_score_f1")
    )
    production_low_f1 = safe_float(
        production_metrics.get("low_score_f1")
    )

    # -----------------------------------------------------
    # 1. MAE 존재 여부 확인
    # -----------------------------------------------------

    if candidate_mae is None:
        return False, [
            "Candidate MAE가 없어 승격 판단 불가"
        ]

    if production_mae is None:
        return False, [
            "Production MAE가 없어 승격 판단 불가"
        ]

    # -----------------------------------------------------
    # 2. Primary Metric: MAE
    # -----------------------------------------------------

    mae_diff = candidate_mae - production_mae

    if mae_diff > MAX_MAE_INCREASE:
        return False, [
            (
                f"MAE 악화: "
                f"candidate={candidate_mae:.4f}, "
                f"production={production_mae:.4f}, "
                f"diff=+{mae_diff:.4f}"
            )
        ]

    if candidate_mae < production_mae:
        reasons.append(
            (
                f"MAE 개선: "
                f"{candidate_mae:.4f} < "
                f"{production_mae:.4f}"
            )
        )
    else:
        reasons.append(
            (
                f"MAE 유지: "
                f"{candidate_mae:.4f} == "
                f"{production_mae:.4f}"
            )
        )

    # -----------------------------------------------------
    # 3. Guardrail: Low-score F1
    # -----------------------------------------------------

    if (
        candidate_low_f1 is not None
        and production_low_f1 is not None
    ):
        low_f1_diff = (
            candidate_low_f1 - production_low_f1
        )

        if low_f1_diff < -MAX_LOW_SCORE_F1_DROP:
            return False, [
                *reasons,
                (
                    f"저평점 F1 과도한 하락: "
                    f"candidate={candidate_low_f1:.4f}, "
                    f"production={production_low_f1:.4f}, "
                    f"diff={low_f1_diff:.4f}, "
                    f"허용={MAX_LOW_SCORE_F1_DROP:.4f}"
                )
            ]

        if low_f1_diff >= 0:
            reasons.append(
                (
                    f"저평점 F1 개선/유지: "
                    f"{candidate_low_f1:.4f} >= "
                    f"{production_low_f1:.4f}"
                )
            )
        else:
            reasons.append(
                (
                    f"저평점 F1 소폭 하락 "
                    f"({low_f1_diff:.4f})이지만 "
                    f"허용 범위 내"
                )
            )

    else:
        reasons.append(
            "저평점 F1 비교 불가 → MAE 기준으로 판단"
        )

    return True, reasons


# =========================================================
# Production pointer 저장
# =========================================================

def save_production_pointer(
    root: Path,
    model_version: str,
    dataset_version: str,
    model_dir: Path,
    best_model_dir: Path,
    train_snapshot_path: str,
    valid_metrics_json_path: str,
    test_metrics_json_path: str,
):
    local_production_dir = (
        root / "data" / "production"
    ).resolve()

    local_production_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    production_json = {
        "model_version": model_version,
        "dataset_version": dataset_version,
        "local_model_dir": str(model_dir),
        "local_best_model_dir": str(best_model_dir),
        "train_snapshot_path": train_snapshot_path,
        "valid_metrics_json_path": valid_metrics_json_path,
        "test_metrics_json_path": test_metrics_json_path,
    }

    production_path = (
        local_production_dir / "current.json"
    )

    with open(
        production_path,
        "w",
        encoding="utf-8",
    ) as f:
        json.dump(
            production_json,
            f,
            ensure_ascii=False,
            indent=2,
        )

    return production_path


# =========================================================
# Main
# =========================================================

def main():
    root = ROOT_DIR

    cfg = load_config(
        str(
            root
            / "configs"
            / "pipeline_config.json"
        )
    )

    db_path = cfg["paths"]["registry_db"]

    # =====================================================
    # 1. Candidate 조회
    # =====================================================

    candidate = get_latest_candidate(db_path)

    if not candidate:
        print("ℹ️ 승격할 candidate 모델 없음")
        return

    (
        model_version,
        dataset_version,
        train_snapshot_path,
        valid_metrics_json_path,
        test_metrics_json_path,
    ) = candidate

    print("\n========================================")
    print("🆕 Candidate Model")
    print("========================================")
    print(f"model_version   : {model_version}")
    print(f"dataset_version : {dataset_version}")

    # =====================================================
    # 2. Candidate 모델 파일 확인
    # =====================================================

    model_dir = (
        root
        / "models"
        / "artifacts"
        / model_version
    ).resolve()

    if not model_dir.exists():
        raise FileNotFoundError(
            f"candidate 모델 디렉토리가 없습니다: "
            f"{model_dir}"
        )

    best_model_dir = model_dir / "best_model"

    if not best_model_dir.exists():
        raise FileNotFoundError(
            f"best_model 디렉토리가 없습니다: "
            f"{best_model_dir}"
        )

    # =====================================================
    # 3. Candidate Metrics
    # =====================================================

    candidate_metrics = load_json(
        test_metrics_json_path
    )

    if not candidate_metrics:
        raise RuntimeError(
            "Candidate test_metrics를 읽을 수 없습니다."
        )

    print_metrics(
        "Candidate TEST Metrics",
        candidate_metrics,
    )

    # =====================================================
    # 4. 기존 Production 조회
    # =====================================================

    production = get_current_production(db_path)

    # -----------------------------------------------------
    # 최초 모델이라 Production이 없는 경우
    # -----------------------------------------------------

    if not production:
        print("\nℹ️ 기존 Production 모델이 없습니다.")
        print("✅ 최초 Candidate를 Production으로 승격합니다.")

        promote_model(
            db_path,
            model_version,
        )

        production_path = save_production_pointer(
            root=root,
            model_version=model_version,
            dataset_version=dataset_version,
            model_dir=model_dir,
            best_model_dir=best_model_dir,
            train_snapshot_path=train_snapshot_path,
            valid_metrics_json_path=valid_metrics_json_path,
            test_metrics_json_path=test_metrics_json_path,
        )

        print(
            f"✅ 최초 Production 승격 완료: "
            f"{model_version}"
        )
        print(
            f"✅ production pointer 저장: "
            f"{production_path}"
        )

        return

    # =====================================================
    # 5. Production Metrics 조회
    # =====================================================

    (
        production_model_version,
        production_dataset_version,
        production_train_snapshot_path,
        production_valid_metrics_path,
        production_test_metrics_path,
    ) = production

    print("\n========================================")
    print("🏆 Current Production Model")
    print("========================================")
    print(
        f"model_version   : "
        f"{production_model_version}"
    )
    print(
        f"dataset_version : "
        f"{production_dataset_version}"
    )

    production_metrics = load_json(
        production_test_metrics_path
    )

    if not production_metrics:
        raise RuntimeError(
            "Production test_metrics를 읽을 수 없습니다."
        )

    print_metrics(
        "Production TEST Metrics",
        production_metrics,
    )

    # =====================================================
    # 6. Candidate vs Production 비교
    # =====================================================

    print("\n========================================")
    print("⚖️ Model Promotion Evaluation")
    print("========================================")

    should_promote, reasons = decide_promotion(
        candidate_metrics=candidate_metrics,
        production_metrics=production_metrics,
    )

    for reason in reasons:
        print(f" - {reason}")

    # =====================================================
    # 7. 승격 실패
    # =====================================================

    if not should_promote:
        print("\n❌ Candidate 승격 조건 미충족")
        print(
            f"🏆 기존 Production 유지: "
            f"{production_model_version}"
        )

        return

    # =====================================================
    # 8. Production 승격
    # =====================================================

    print("\n✅ Candidate 승격 조건 충족")

    promote_model(
        db_path,
        model_version,
    )

    # =====================================================
    # 9. Production Pointer 갱신
    # =====================================================

    production_path = save_production_pointer(
        root=root,
        model_version=model_version,
        dataset_version=dataset_version,
        model_dir=model_dir,
        best_model_dir=best_model_dir,
        train_snapshot_path=train_snapshot_path,
        valid_metrics_json_path=valid_metrics_json_path,
        test_metrics_json_path=test_metrics_json_path,
    )

    print("\n========================================")
    print("🎉 Production Promotion Complete")
    print("========================================")

    print(
        f"✅ 이전 Production : "
        f"{production_model_version}"
    )

    print(
        f"✅ 신규 Production : "
        f"{model_version}"
    )

    print(
        f"✅ production pointer 저장: "
        f"{production_path}"
    )


if __name__ == "__main__":
    main()
