# -*- coding: utf-8 -*-
from collections import defaultdict


def round_to_half(x: float) -> float:
    return round(x * 2.0) / 2.0


def get_user_external_ratio(user_review_count: int):
    if user_review_count >= 30:
        return 0.8, 0.2
    elif user_review_count >= 10:
        return 0.7, 0.3
    return 0.6, 0.4


def aggregate_bakery_scores(external_review_rows, user_score_rows):
    """
    external_review_rows 예시:
    [
      {"bakery_id": "...", "pred_service": 4.5, "low_score_prob": 0.03},
      ...
    ]

    user_score_rows 예시:
    [
      {"bakery_id": "...", "score": 4.0},
      ...
    ]
    """
    user_map = defaultdict(list)
    external_map = defaultdict(list)

    for row in user_score_rows:
        user_map[row["bakery_id"]].append(float(row["score"]))

    for row in external_review_rows:
        external_map[row["bakery_id"]].append(float(row["pred_service"]))

    all_bakery_ids = set(user_map.keys()) | set(external_map.keys())

    results = []
    for bakery_id in all_bakery_ids:
        user_scores = user_map.get(bakery_id, [])
        external_scores = external_map.get(bakery_id, [])

        user_count = len(user_scores)
        external_count = len(external_scores)

        user_avg = sum(user_scores) / user_count if user_count > 0 else None
        external_avg = sum(external_scores) / external_count if external_count > 0 else None

        if user_avg is not None and external_avg is not None:
            user_ratio, external_ratio = get_user_external_ratio(user_count)
            final_score = user_avg * user_ratio + external_avg * external_ratio
        elif user_avg is not None:
            final_score = user_avg
        elif external_avg is not None:
            final_score = external_avg
        else:
            final_score = None

        if final_score is not None:
            final_score = round_to_half(final_score)

        results.append({
            "bakery_id": bakery_id,
            "user_avg_score": user_avg,
            "external_avg_score": external_avg,
            "final_score": final_score,
            "user_review_count": user_count,
            "external_review_count": external_count,
        })

    return results