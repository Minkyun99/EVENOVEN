# -*- coding: utf-8 -*-
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import json
from datetime import datetime
from collections import defaultdict

from utils.bq_utils import load_config
from utils.registry import get_production_model


def load_jsonl(path: Path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def round_to_half(x: float) -> float:
    return round(x * 2.0) / 2.0


def main():
    root = ROOT_DIR
    cfg = load_config(str(root / "configs" / "pipeline_config.json"))

    prod = get_production_model(cfg["paths"]["registry_db"])
    if not prod:
        raise RuntimeError("production 모델이 없습니다.")

    infer_dir = (root / "data" / "inference_outputs").resolve()
    infer_files = sorted(infer_dir.glob("review_text_rate_*.jsonl"), reverse=True)
    if not infer_files:
        raise RuntimeError("리뷰 단위 추론 결과 파일이 없습니다.")

    latest_infer = infer_files[0]
    review_rows = load_jsonl(latest_infer)

    grouped_scores = defaultdict(list)

    # bakery_id별 text_rate 묶기
    for row in review_rows:
        bakery_id = row.get("bakery_id")
        text_rate = row.get("text_rate")

        if not bakery_id or text_rate is None:
            continue

        grouped_scores[bakery_id].append(float(text_rate))

    bakery_results = []
    for bakery_id, scores in grouped_scores.items():
        if not scores:
            continue

        avg_score = sum(scores) / len(scores)
        avg_score = round_to_half(avg_score)

        # 최종 GCS 업로드 포맷에 맞춤
        bakery_results.append({
            "bakery_id": bakery_id,
            "text_rate": avg_score,
        })

    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    out_path = infer_dir / f"bakery_text_rate_results_{ts}.jsonl"

    with open(out_path, "w", encoding="utf-8") as f:
        for row in bakery_results:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"✅ bakery_id 기준 평균 text_rate 집계 완료: {out_path}")
    print(f"✅ 총 빵집 수: {len(bakery_results)}")


if __name__ == "__main__":
    main()