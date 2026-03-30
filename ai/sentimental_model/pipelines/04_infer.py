# -*- coding: utf-8 -*-
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import json
import math
from datetime import datetime

import torch
from transformers import AutoTokenizer

from utils.bq_utils import (
    load_config,
    get_bq_client,
    fetch_recent_batch_ids,
    fetch_bakery_reviews_for_inference,
)
from utils.registry import get_production_model


def main():
    root = ROOT_DIR
    cfg = load_config(str(root / "configs" / "pipeline_config.json"))

    prod = get_production_model(cfg["paths"]["registry_db"])
    if not prod:
        raise RuntimeError("production 모델이 없습니다.")

    model_version = prod["model_version"]
    model_dir = (root / "models" / "artifacts" / model_version / "best_model").resolve()
    if not model_dir.exists():
        raise FileNotFoundError(f"production 모델 디렉토리가 없습니다: {model_dir}")

    client = get_bq_client(
        project_id=cfg["project_id"],
        credential_path=cfg["credential_path"],
    )

    print("🔍 최근 배치 리스트 확인 중...")
    target_batches = fetch_recent_batch_ids(client, limit=100)
    if not target_batches:
        print("❌ 대상 batch가 없습니다.")
        return

    latest_batch = target_batches[0]
    print(f"✅ 대상 batch: {target_batches}")
    print("📌 최신 batch 감지 이후 전체 bakery 리뷰 기준 재추론을 수행합니다.")

    bakery_data = fetch_bakery_reviews_for_inference(client, target_batches)
    if not bakery_data:
        print("ℹ️ 추론할 bakery 데이터가 없습니다.")
        return

    sys.path.append(str((root / "models").resolve()))
    from model4 import (
        load_trained_model,
        normalize_korean_review,
        clip_score,
        regression_to_service_score,
    )

    device = "cuda" if torch.cuda.is_available() else "cpu"

    print("📦 tokenizer / model 1회 로드 중...")
    tokenizer = AutoTokenizer.from_pretrained(str(model_dir))
    model, meta = load_trained_model(str(model_dir))
    model.to(device)
    model.eval()

    service_score_min = float(meta.get("service_score_min", 0.5))
    service_score_max = float(meta.get("service_score_max", 5.0))
    max_length = int(cfg["training"]["max_length"])

    review_level_rows = []

    with torch.no_grad():
        for bakery in bakery_data:
            bakery_id = bakery["bakery_id"]
            place_name = bakery["place_name"]

            for review in bakery.get("reviews", []):
                review_content = review.get("review_content")
                if not review_content:
                    continue

                text = normalize_korean_review(review_content)

                enc = tokenizer(
                    text,
                    truncation=True,
                    max_length=max_length,
                    return_tensors="pt",
                )

                enc.pop("token_type_ids", None)
                enc = {k: v.to(device) for k, v in enc.items()}

                output = model(**enc)
                logits = output["logits"].detach().cpu().numpy()

                if logits.ndim == 1:
                    logits = logits.reshape(1, -1)

                pred_raw = float(logits[0, 0])
                low_logit = float(logits[0, 1]) if logits.shape[1] > 1 else 0.0

                pred_clip = clip_score(pred_raw, 1.0, 5.0)
                text_rate = regression_to_service_score(
                    pred_clip,
                    lo=service_score_min,
                    hi=service_score_max,
                )
                low_score_prob = 1.0 / (1.0 + math.exp(-low_logit))

                review_level_rows.append({
                    "bakery_id": bakery_id,
                    "place_name": place_name,
                    "review_content": review_content,
                    "score_original": review.get("score_original"),
                    "text_rate_raw": pred_raw,
                    "text_rate": text_rate,
                    "low_score_prob": low_score_prob,
                    "model_version": model_version,
                    "latest_batch": latest_batch,
                })

    out_dir = (root / "data" / "inference_outputs").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    out_path = out_dir / f"review_text_rate_{ts}.jsonl"
    meta_path = out_dir / f"review_text_rate_{ts}.meta.json"

    with open(out_path, "w", encoding="utf-8") as f:
        for row in review_level_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump({
            "model_version": model_version,
            "latest_batch": latest_batch,
            "review_count": len(review_level_rows),
            "bakery_count": len(bakery_data),
            "output_path": str(out_path),
        }, f, ensure_ascii=False, indent=2)

    print(f"✅ 리뷰 단위 text_rate 전체 재추론 완료: {out_path}")
    print(f"✅ 총 리뷰 수: {len(review_level_rows)}")
    print(f"✅ 총 가게 수: {len(bakery_data)}")


if __name__ == "__main__":
    main()