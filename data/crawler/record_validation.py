from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Tuple

# Operational required fields for raw outputs by mode.
# These are crawler-level required keys for dedup/upsert.
REQUIRED_FIELDS_BY_MODE: Dict[str, Tuple[str, ...]] = {
    "place": ("source", "source_place_id", "collected_at"),
    "review": ("source", "source_place_id", "source_review_id", "collected_at"),
    "post": ("source", "source_post_id", "collected_at"),
    "comment": ("source", "collected_at"),
    "menu": ("source", "source_place_id", "collected_at"),
    "waiting_snapshot": ("source", "source_place_id", "collected_at"),
    "search_result": ("source", "source_place_id", "collected_at"),
    "trend_series": ("source", "collected_at"),
    "video": ("source", "collected_at"),
}


def is_nullish(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def required_fields_for_mode(mode: str) -> Tuple[str, ...]:
    return REQUIRED_FIELDS_BY_MODE.get(str(mode or "").strip().lower(), ())


def required_null_counts(rows: Iterable[Mapping[str, Any]], mode: str) -> Dict[str, int]:
    required = required_fields_for_mode(mode)
    counts: Dict[str, int] = {}
    if not required:
        return counts

    for row in rows:
        for field in required:
            if is_nullish(row.get(field)):  # type: ignore[arg-type]
                counts[field] = counts.get(field, 0) + 1
    return counts


def has_required_null(rows: List[Mapping[str, Any]], mode: str) -> bool:
    if not rows:
        return False
    return bool(required_null_counts(rows, mode))
