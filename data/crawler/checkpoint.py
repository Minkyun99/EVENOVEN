import json
import os
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_state(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _coerce_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def get_mode_cursor(state: Dict[str, Any], mode: str) -> int:
    if not isinstance(state, dict):
        return 0

    mode_cursors = state.get("mode_cursors")
    if isinstance(mode_cursors, dict) and mode in mode_cursors:
        return max(0, _coerce_int(mode_cursors.get(mode), 0))

    if state.get("mode") == mode:
        return max(0, _coerce_int(state.get("seed_cursor"), 0))

    return 0


def next_mode_state(state: Dict[str, Any], mode: str, cursor: int) -> Dict[str, Any]:
    current = max(0, _coerce_int(cursor, 0))
    mode_cursors: Dict[str, int] = {}

    existing = state.get("mode_cursors") if isinstance(state, dict) else None
    if isinstance(existing, dict):
        for key, value in existing.items():
            if not isinstance(key, str):
                continue
            mode_cursors[key] = max(0, _coerce_int(value, 0))

    legacy_mode = state.get("mode") if isinstance(state, dict) else None
    if isinstance(legacy_mode, str) and legacy_mode and legacy_mode not in mode_cursors:
        mode_cursors[legacy_mode] = max(0, _coerce_int(state.get("seed_cursor"), 0))

    mode_cursors[mode] = current

    return {
        "seed_cursor": current,
        "mode": mode,
        "mode_cursors": mode_cursors,
    }


def save_state_atomic(path: str, state: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = dict(state)
    payload["updated_at"] = utc_now_iso()

    fd, tmp_path = tempfile.mkstemp(prefix=".state_", dir=os.path.dirname(path), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
