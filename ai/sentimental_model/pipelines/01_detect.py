# -*- coding: utf-8 -*-
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.bq_utils import load_config, get_bq_client, fetch_recent_batch_ids
from utils.registry import get_batch_state, upsert_batch_state


def main():
    config_path = ROOT_DIR / "configs" / "pipeline_config.json"
    cfg = load_config(str(config_path))

    client = get_bq_client(
        project_id=cfg["project_id"],
        credential_path=cfg["credential_path"],
    )

    recent_batches = fetch_recent_batch_ids(client, limit=100)
    if not recent_batches:
        result = {
            "success": True,
            "has_new_batch": False,
            "latest_batch": None,
            "last_seen_batch": None,
            "message": "최근 batch 없음",
        }
        print(json.dumps(result, ensure_ascii=False))
        return

    latest_batch = recent_batches[0]
    state = get_batch_state(cfg["paths"]["registry_db"], "bakery_review")
    last_seen = state["last_seen_batch_id"] if state else None

    has_new_batch = latest_batch != last_seen

    if has_new_batch:
        upsert_batch_state(
            cfg["paths"]["registry_db"],
            "bakery_review",
            last_seen_batch_id=latest_batch,
        )

    result = {
        "success": True,
        "has_new_batch": has_new_batch,
        "latest_batch": latest_batch,
        "last_seen_batch": last_seen,
        "should_run_training": has_new_batch,
        "should_run_inference": True,
        "message": (
            "신규 batch 감지: 재학습 후 전체 데이터 재추론 수행"
            if has_new_batch
            else "신규 batch 없음: 재학습은 생략하고 전체 데이터 재추론만 수행"
        ),
    }

    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()