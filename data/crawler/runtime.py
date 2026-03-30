from __future__ import annotations

import hashlib
import json
import os
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Mapping

from .franchise_filter import FranchiseFilter
from .schema_normalize import normalize_lat_lng


# Explicit region keywords per fixed partition.
PARTITION_KEYWORDS: dict[int, tuple[str, ...]] = {
    0: ("서울특별시", "서울시", "서울", "seoul"),
    1: ("경기도", "경기", "인천광역시", "인천시", "인천", "gyeonggi", "incheon"),
    2: ("부산광역시", "부산시", "부산", "울산광역시", "울산시", "울산", "경상남도", "경남", "busan", "ulsan", "gyeongnam"),
    3: ("대구광역시", "대구시", "대구", "경상북도", "경북", "daegu", "gyeongbuk"),
    4: (
        "광주광역시",
        "광주시",
        "광주",
        "전라남도",
        "전남",
        "전라북도",
        "전북",
        "전북특별자치도",
        "제주특별자치도",
        "제주도",
        "제주",
        "gwangju",
        "jeollanam",
        "jeollabuk",
        "jeolla",
        "jeju",
    ),
    5: (
        "대전광역시",
        "대전시",
        "대전",
        "세종특별자치시",
        "세종시",
        "세종",
        "충청남도",
        "충남",
        "충청북도",
        "충북",
        "강원특별자치도",
        "강원도",
        "강원",
        "daejeon",
        "sejong",
        "chungcheong",
        "chungnam",
        "chungbuk",
        "gangwon",
    ),
}


@dataclass
class AppConfig:
    source: str
    part: int
    mode: str
    max_items: int | None
    headful: bool
    sleep_base_ms: int
    data_root: str
    dt: str


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def ensure_dirs(data_root: str) -> None:
    os.makedirs(os.path.join(data_root, "raw"), exist_ok=True)
    os.makedirs(os.path.join(data_root, "state"), exist_ok=True)
    os.makedirs(os.path.join(data_root, "logs"), exist_ok=True)
    os.makedirs(os.path.join(data_root, "seed"), exist_ok=True)


def _infer_data_root_from_seed_path(path: str) -> str:
    seed_dir = os.path.dirname(os.path.abspath(path))
    if os.path.basename(seed_dir).lower() == "seed":
        return os.path.dirname(seed_dir)
    return seed_dir


def _normalize_probe_text(value: str) -> str:
    return unicodedata.normalize("NFKC", str(value or "")).strip().lower()


def _seed_probe_texts(seed: Mapping[str, Any]) -> List[str]:
    texts: List[str] = []

    def add(v: Any) -> None:
        if isinstance(v, str):
            n = _normalize_probe_text(v)
            if n:
                texts.append(n)

    for key in ("district", "road_address", "jibun_address"):
        add(seed.get(key))

    raw = seed.get("raw")
    if isinstance(raw, Mapping):
        for key in ("도로명주소", "지번주소", "소재지전체주소", "소재지도로명주소", "소재지지번주소"):
            add(raw.get(key))

    return texts


def _looks_mojibake(value: str) -> bool:
    text = str(value or "")
    if not text:
        return False
    question_ratio = text.count("?") / max(1, len(text))
    hangul_count = sum(1 for ch in text if "\uac00" <= ch <= "\ud7a3")
    cjk_count = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    if question_ratio >= 0.12:
        return True
    if hangul_count == 0 and cjk_count >= 2:
        return True
    return False


def resolve_part(seed: Mapping[str, Any]) -> int:
    probe_texts = _seed_probe_texts(seed)
    for text in probe_texts:
        for part in range(6):
            keywords = PARTITION_KEYWORDS.get(part, ())
            if any(k.lower() in text for k in keywords):
                return part

    # Fallback: deterministic assignment so every row belongs to one partition.
    key = "|".join(
        [
            str(seed.get("name") or ""),
            str(seed.get("district") or ""),
            str(seed.get("road_address") or ""),
            str(seed.get("jibun_address") or ""),
        ]
    )
    digest = stable_hash(key)
    return int(digest[:8], 16) % 6


def load_seed_jsonl(path: str, logger: Any | None = None) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    filter_obj = FranchiseFilter.from_env(data_root=_infer_data_root_from_seed_path(path), logger=logger)
    mojibake_name_count = 0

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            item = normalize_lat_lng(json.loads(line))
            if filter_obj.is_franchise(item):
                continue
            if _looks_mojibake(str(item.get("name") or "")):
                mojibake_name_count += 1
            rows.append(item)

    if logger and rows:
        ratio = mojibake_name_count / len(rows)
        if ratio >= 0.05:
            logger.warning(
                "seed file appears mojibake-corrupted names=%s/%s (%.1f%%). rerun seed update before crawl.",
                mojibake_name_count,
                len(rows),
                ratio * 100.0,
            )
    return rows


def in_part(seed: Dict[str, Any], part: int) -> bool:
    return resolve_part(seed) == part


def filter_seeds_for_part(seeds: Iterable[Dict[str, Any]], part: int) -> List[Dict[str, Any]]:
    return [s for s in seeds if in_part(s, part)]


def output_dir(data_root: str, source: str, part: int, dt: str) -> str:
    return os.path.join(data_root, "raw", source, f"part={part}", f"dt={dt}")


def state_path(data_root: str, source: str, part: int) -> str:
    return os.path.join(data_root, "state", f"{source}_part{part}.json")
