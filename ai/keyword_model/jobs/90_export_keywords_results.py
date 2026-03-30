# jobs/export_keywords_results.py
from __future__ import annotations
import json
from pathlib import Path
from typing import Dict, Any, Iterable, List

def iter_jsonl(path: str):
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)

def export_keyword_rows(
    raw_input_path: str,
    infer_fn,
) -> List[Dict[str, Any]]:
    rows = []
    for item in iter_jsonl(raw_input_path):
        bakery_id = item.get("bakery_id")
        reviews = item.get("reviews", []) or []
        review_keywords = item.get("review_keywords", []) or []

        infer_result = infer_fn(
            bakery_id=bakery_id,
            reviews=reviews,
            review_keywords=review_keywords,
            place_name=item.get("place_name"),
        )

        rows.append({
            "bakery_id": bakery_id,
            "keywords": infer_result.get("final_keywords", []),
            "keyword_details": infer_result,
        })
    return rows