# -*- coding: utf-8 -*-
import json
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.bq_utils import load_config
from utils.registry import get_batch_state, upsert_batch_state


def run_step(script_name: str, capture_json: bool = False):
    root = Path(__file__).resolve().parent
    script_path = root / script_name

    print(f"\n🚀 STEP 실행: {script_name}")
    completed = subprocess.run(
        ["python", str(script_path)],
        check=True,
        text=True,
        capture_output=capture_json,
    )

    if capture_json:
        stdout = (completed.stdout or "").strip()
        if stdout:
            print(stdout)
            return json.loads(stdout)
        return None

    return None


def main():
    root = ROOT_DIR
    cfg = load_config(str(root / "configs" / "pipeline_config.json"))

    # 1. 신규 batch 감지
    detect_result = run_step("01_detect.py", capture_json=True)
    if not detect_result:
        raise RuntimeError("01_detect.py 결과를 읽지 못했습니다.")

    if not detect_result.get("success", False):
        raise RuntimeError(f"01_detect.py 실패: {detect_result}")

    latest_batch = detect_result.get("latest_batch")
    has_new_batch = detect_result.get("has_new_batch", False)

    print(f"\n📌 detect_result={detect_result}")

    # 신규 batch가 없으면 종료
    if not has_new_batch:
        print("\nℹ️ 신규 batch 없음 → 재학습/재추론/GCS 업로드 생략")
        return

    # 2. 신규 batch가 있으면 전체 실행
    steps = [
        "02_train.py",
        "03_upload_model.py",
        "04_infer.py",
        "05_aggregate.py",
        "06_upload_scores.py",
    ]

    for step in steps:
        run_step(step)

    # 3. 상태 갱신
    upsert_batch_state(
        cfg["paths"]["registry_db"],
        "bakery_review",
        last_trained_batch_id=latest_batch,
        last_scored_batch_id=latest_batch,
    )

    state = get_batch_state(cfg["paths"]["registry_db"], "bakery_review")
    print("\n✅ 전체 파이프라인 완료")
    print(f"✅ 최종 batch_state={state}")


if __name__ == "__main__":
    main()