# utils/state_manager.py
# -*- coding: utf-8 -*-

"""
state 디렉토리 내 JSON 상태 파일 관리 유틸

기능:
1. state 경로 생성
2. JSON state load/save
3. 주요 state 파일 전용 helper
4. lock 파일 생성/해제
5. state 존재 여부 확인

기본 전제:
- state_dir 는 프로젝트 루트 기준 "state"
- 모든 상태 파일은 JSON으로 저장
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional


# =========================================================
# 공통 유틸
# =========================================================
def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _default_state_dir(state_dir: str | Path | None = None) -> Path:
    if state_dir is None:
        return Path("state")
    return Path(state_dir)


# =========================================================
# 파일 경로 helper
# =========================================================
def get_state_path(filename: str, state_dir: str | Path | None = None) -> Path:
    base_dir = _default_state_dir(state_dir)
    ensure_dir(base_dir)
    return base_dir / filename


def get_retrain_request_path(state_dir: str | Path | None = None) -> Path:
    return get_state_path("retrain_request.json", state_dir)


def get_last_train_state_path(state_dir: str | Path | None = None) -> Path:
    return get_state_path("last_train_state.json", state_dir)


def get_last_keyword_state_path(state_dir: str | Path | None = None) -> Path:
    return get_state_path("last_keyword_state.json", state_dir)


def get_last_batch_state_path(state_dir: str | Path | None = None) -> Path:
    return get_state_path("last_batch_state.json", state_dir)


def get_pipeline_lock_path(state_dir: str | Path | None = None) -> Path:
    return get_state_path("pipeline.lock", state_dir)


# =========================================================
# JSON I/O
# =========================================================
def load_json_state(
    path: str | Path,
    default: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if default is None:
        default = {}

    p = Path(path)
    if not p.exists():
        return default

    try:
        with p.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else default
    except Exception:
        return default


def save_json_state(
    path: str | Path,
    data: Dict[str, Any],
) -> None:
    p = Path(path)
    ensure_dir(p.parent)
    with p.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def delete_state(path: str | Path) -> bool:
    p = Path(path)
    if p.exists():
        p.unlink(missing_ok=True)
        return True
    return False


def state_exists(path: str | Path) -> bool:
    return Path(path).exists()


# =========================================================
# retrain_request helper
# =========================================================
def load_retrain_request(state_dir: str | Path | None = None) -> Dict[str, Any]:
    return load_json_state(get_retrain_request_path(state_dir), default={})


def save_retrain_request(
    payload: Dict[str, Any],
    state_dir: str | Path | None = None,
) -> Path:
    path = get_retrain_request_path(state_dir)
    save_json_state(path, payload)
    return path


def delete_retrain_request(state_dir: str | Path | None = None) -> bool:
    return delete_state(get_retrain_request_path(state_dir))


def has_retrain_request(state_dir: str | Path | None = None) -> bool:
    return state_exists(get_retrain_request_path(state_dir))


# =========================================================
# last_train_state helper
# =========================================================
def load_last_train_state(state_dir: str | Path | None = None) -> Dict[str, Any]:
    return load_json_state(get_last_train_state_path(state_dir), default={})


def save_last_train_state(
    payload: Dict[str, Any],
    state_dir: str | Path | None = None,
) -> Path:
    path = get_last_train_state_path(state_dir)
    save_json_state(path, payload)
    return path


# =========================================================
# last_keyword_state helper
# =========================================================
def load_last_keyword_state(state_dir: str | Path | None = None) -> Dict[str, Any]:
    return load_json_state(get_last_keyword_state_path(state_dir), default={})


def save_last_keyword_state(
    payload: Dict[str, Any],
    state_dir: str | Path | None = None,
) -> Path:
    path = get_last_keyword_state_path(state_dir)
    save_json_state(path, payload)
    return path


# =========================================================
# last_batch_state helper
# =========================================================
def load_last_batch_state(state_dir: str | Path | None = None) -> Dict[str, Any]:
    return load_json_state(get_last_batch_state_path(state_dir), default={})


def save_last_batch_state(
    payload: Dict[str, Any],
    state_dir: str | Path | None = None,
) -> Path:
    path = get_last_batch_state_path(state_dir)
    save_json_state(path, payload)
    return path


# =========================================================
# lock helper
# =========================================================
def acquire_lock(
    state_dir: str | Path | None = None,
    extra_payload: Optional[Dict[str, Any]] = None,
) -> Path:
    """
    pipeline.lock 생성
    이미 존재하면 예외 발생
    """
    lock_path = get_pipeline_lock_path(state_dir)

    if lock_path.exists():
        raise RuntimeError(f"Lock file already exists: {lock_path}")

    payload: Dict[str, Any] = {
        "locked_at": now_iso(),
        "pid": os.getpid(),
    }

    if extra_payload:
        payload.update(extra_payload)

    save_json_state(lock_path, payload)
    return lock_path


def release_lock(state_dir: str | Path | None = None) -> bool:
    return delete_state(get_pipeline_lock_path(state_dir))


def is_locked(state_dir: str | Path | None = None) -> bool:
    return state_exists(get_pipeline_lock_path(state_dir))


def load_lock_info(state_dir: str | Path | None = None) -> Dict[str, Any]:
    return load_json_state(get_pipeline_lock_path(state_dir), default={})