# -*- coding: utf-8 -*-
import sys
import json
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.registry import init_registry


def main():
    config_path = Path(__file__).resolve().parent.parent / "configs" / "pipeline_config.json"
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    init_registry(cfg["paths"]["registry_db"])
    print("✅ registry 초기화 완료")


if __name__ == "__main__":
    main()