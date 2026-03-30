# utils/config_loader.py
# -*- coding: utf-8 -*-

"""
YAML 기반 설정 로더 유틸

기능:
1. YAML 로드
2. 중첩 key 안전 조회 (deep_get)
3. 경로 절대경로 변환 (resolve_path)
4. config flatten (디버깅용)
5. 환경 변수 치환 (선택적)

사용 예:
config = load_yaml_config("configs/pipeline.yaml")

project_id = deep_get(config, "gcp.project_id", "evenoven")
raw_path = resolve_path(root_dir, deep_get(config, "paths.data.raw_input"))
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict

import yaml


# =========================================================
# YAML 로드
# =========================================================
def load_yaml_config(config_path: str) -> Dict[str, Any]:
    path = Path(config_path)

    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    # 환경 변수 치환 적용
    data = _resolve_env_vars(data)

    return data


# =========================================================
# 중첩 key 안전 조회
# =========================================================
def deep_get(data: Dict[str, Any], key_path: str, default: Any = None) -> Any:
    """
    예:
    deep_get(config, "paths.models.production_dir")
    """

    current: Any = data
    for key in key_path.split("."):
        if not isinstance(current, dict) or key not in current:
            return default
        current = current[key]

    return current


# =========================================================
# 경로 절대화
# =========================================================
def resolve_path(root_dir: str | Path, value: str) -> str:
    """
    상대경로 → 절대경로 변환
    """
    if not value:
        return value

    p = Path(value)

    if p.is_absolute():
        return str(p)

    return str((Path(root_dir) / p).resolve())


# =========================================================
# 환경 변수 치환
# =========================================================
def _resolve_env_vars(data: Any) -> Any:
    """
    YAML 내부에서 ${VAR_NAME} 형태를 환경 변수로 치환

    예:
    credentials: "${GCP_KEY_PATH}"
    """
    if isinstance(data, dict):
        return {k: _resolve_env_vars(v) for k, v in data.items()}

    if isinstance(data, list):
        return [_resolve_env_vars(v) for v in data]

    if isinstance(data, str):
        return _replace_env_var(data)

    return data


def _replace_env_var(value: str) -> str:
    if value.startswith("${") and value.endswith("}"):
        env_key = value[2:-1]
        return os.getenv(env_key, value)

    return value


# =========================================================
# config flatten (디버깅용)
# =========================================================
def flatten_config(data: Dict[str, Any], parent_key: str = "", sep: str = ".") -> Dict[str, Any]:
    """
    중첩된 config를 평탄화

    예:
    {
      "gcp": {
        "project_id": "evenoven"
      }
    }

    →

    {
      "gcp.project_id": "evenoven"
    }
    """
    items: Dict[str, Any] = {}

    for k, v in data.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k

        if isinstance(v, dict):
            items.update(flatten_config(v, new_key, sep=sep))
        else:
            items[new_key] = v

    return items


# =========================================================
# debug print (옵션)
# =========================================================
def print_config(data: Dict[str, Any]) -> None:
    """
    config 내용을 보기 좋게 출력
    """
    import json

    print(json.dumps(data, ensure_ascii=False, indent=2))