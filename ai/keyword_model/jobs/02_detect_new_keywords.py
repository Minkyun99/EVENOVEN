# jobs/detect_new_keywords.py
# -*- coding: utf-8 -*-

"""
신규 키워드 탐지 및 재학습 요청 생성 스크립트

기능:
1. extract_new_keyword.py 실행 (옵션)
2. 신규 키워드 결과 로드
3. base_keywords + alias_keywords 기준 canonical normalize
4. 이전 실행 결과와 비교하여 실제 신규 canonical 키워드 계산
5. 규칙 기반 retrain 필요 여부 판단
6. state/retrain_request.json 생성
7. state/last_keyword_state.json 갱신
8. report 저장

실행 예:
python jobs/detect_new_keywords.py ^
  --extract_script scripts/extract_new_keyword.py ^
  --run_extract ^
  --base_keywords artifacts/keywords/base_keywords.json ^
  --alias_keywords artifacts/keywords/alias_keywords.json ^
  --new_keywords_output artifacts/keywords/new_keyword_latest.json ^
  --state_dir state ^
  --report_dir artifacts/reports/retrain ^
  --log_file artifacts/logs/detect_new_keywords.log

extract_new_keyword.py를 이미 별도로 돌린 경우:
python jobs/detect_new_keywords.py ^
  --base_keywords artifacts/keywords/base_keywords.json ^
  --alias_keywords artifacts/keywords/alias_keywords.json ^
  --new_keywords_output artifacts/keywords/new_keyword_latest.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# =========================
# state manager import
# =========================
try:
    from utils.state_manager import (
        load_last_keyword_state,
        save_last_keyword_state,
        save_retrain_request,
        get_last_keyword_state_path,
        get_retrain_request_path,
    )
except Exception:
    # fallback
    def _ensure_dir(path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)

    def _state_base(state_dir: str | Path | None = None) -> Path:
        return Path("state") if state_dir is None else Path(state_dir)

    def _read_json(path: Path, default: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if default is None:
            default = {}
        if not path.exists():
            return default
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else default
        except Exception:
            return default

    def _write_json(path: Path, data: Dict[str, Any]) -> None:
        _ensure_dir(path.parent)
        with path.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def get_last_keyword_state_path(state_dir: str | Path | None = None) -> Path:
        return _state_base(state_dir) / "last_keyword_state.json"

    def get_retrain_request_path(state_dir: str | Path | None = None) -> Path:
        return _state_base(state_dir) / "retrain_request.json"

    def load_last_keyword_state(state_dir: str | Path | None = None) -> Dict[str, Any]:
        return _read_json(get_last_keyword_state_path(state_dir), default={})

    def save_last_keyword_state(
        payload: Dict[str, Any],
        state_dir: str | Path | None = None,
    ) -> Path:
        path = get_last_keyword_state_path(state_dir)
        _write_json(path, payload)
        return path

    def save_retrain_request(
        payload: Dict[str, Any],
        state_dir: str | Path | None = None,
    ) -> Path:
        path = get_retrain_request_path(state_dir)
        _write_json(path, payload)
        return path


# =========================
# 데이터 클래스
# =========================
@dataclass
class DetectSummary:
    success: bool
    detected_at: str
    extract_ran: bool
    extract_return_code: Optional[int]
    new_keywords_output: str
    base_keywords_path: str
    alias_keywords_path: str
    state_path: str
    report_path: str

    current_hash: str
    previous_hash: str

    base_canonical_count: int
    current_candidate_count: int
    current_candidate_unique_count: int

    current_new_count: int
    recurring_count: int

    by_category_new_count: Dict[str, int]
    by_category_recurring_count: Dict[str, int]

    trigger_score: int
    should_retrain: bool
    retrain_reason: List[str]
    retrain_request_path: Optional[str]

    error: Optional[str] = None


# =========================
# 로깅 / 유틸
# =========================
def now_str() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, data: Dict[str, Any]) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def read_json(path: Path, default: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if default is None:
        default = {}
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else default
    except Exception:
        return default


def stable_hash(data: Any) -> str:
    dumped = json.dumps(data, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(dumped.encode("utf-8")).hexdigest()


def normalize_text(text: str) -> str:
    return " ".join(str(text).strip().split())


def unique_keep_order(items: List[str]) -> List[str]:
    seen = set()
    result = []
    for x in items:
        if x not in seen:
            seen.add(x)
            result.append(x)
    return result


def safe_log_text(text: Optional[str]) -> str:
    """
    Windows 콘솔(cp949) / 깨진 유니코드 환경에서도
    logger가 최대한 안전하게 출력할 수 있도록 정리
    """
    if text is None:
        return ""

    if not isinstance(text, str):
        text = str(text)

    cleaned = text.replace("\x00", "")
    cleaned = cleaned.encode("utf-8", errors="replace").decode("utf-8", errors="replace")
    return cleaned


def tail_text(text: str, max_lines: int = 120) -> str:
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text
    return "\n".join(lines[-max_lines:])


def setup_logger(log_file: Path) -> logging.Logger:
    ensure_dir(log_file.parent)

    logger = logging.getLogger("detect_new_keywords")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(formatter)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(formatter)

    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


# =========================
# extract 실행
# =========================
def run_extract_script(
    logger: logging.Logger,
    extract_script: Path,
    python_bin: str,
    new_keywords_output: Path,
    extra_args: Optional[List[str]] = None,
) -> Tuple[int, str]:
    if extra_args is None:
        extra_args = []

    cmd = [python_bin, str(extract_script)] + extra_args

    logger.info("extract_new_keyword.py 실행: %s", " ".join(cmd))
    completed = subprocess.run(
        cmd,
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )

    stdout_text = safe_log_text(completed.stdout or "")
    stderr_text = safe_log_text(completed.stderr or "")

    stdout_for_log = tail_text(stdout_text.strip(), max_lines=120) or "(empty)"
    stderr_for_log = tail_text(stderr_text.strip(), max_lines=120)

    try:
        logger.info("extract stdout:\n%s", stdout_for_log)
    except UnicodeEncodeError:
        logger.info(
            "extract stdout:\n%s",
            stdout_for_log.encode("cp949", errors="replace").decode("cp949", errors="replace"),
        )

    if stderr_for_log:
        try:
            logger.warning("extract stderr:\n%s", stderr_for_log)
        except UnicodeEncodeError:
            logger.warning(
                "extract stderr:\n%s",
                stderr_for_log.encode("cp949", errors="replace").decode("cp949", errors="replace"),
            )

    if completed.returncode != 0:
        logger.warning("extract_new_keyword.py 종료 코드: %s", completed.returncode)

    if not new_keywords_output.exists():
        logger.warning("추출 스크립트 실행 후 결과 파일이 아직 존재하지 않습니다: %s", new_keywords_output)

    return completed.returncode, stdout_text


# =========================
# 키워드 로드 / 파싱
# =========================
DEFAULT_CATEGORIES = [
    "menu",
    "taste",
    "texture",
    "topping",
    "shape",
    "size",
    "ingredient",
    "mood",
    "style",
    "store",
    "region",
    "event",
]


def load_base_keywords(path: Path) -> Dict[str, Set[str]]:
    data = read_json(path, default={})
    result: Dict[str, Set[str]] = {}

    for cat, value in data.items():
        if isinstance(value, list):
            result[cat] = {normalize_text(v) for v in value if normalize_text(v)}
        else:
            result[cat] = set()

    return result


def load_alias_keywords(path: Path) -> Dict[str, Dict[str, str]]:
    raw = read_json(path, default={})
    result: Dict[str, Dict[str, str]] = {}

    for cat, mapping in raw.items():
        cat_map: Dict[str, str] = {}
        if not isinstance(mapping, dict):
            result[cat] = cat_map
            continue

        for canonical, aliases in mapping.items():
            canonical_n = normalize_text(canonical)
            if not canonical_n:
                continue

            cat_map[canonical_n] = canonical_n

            if isinstance(aliases, list):
                for alias in aliases:
                    alias_n = normalize_text(alias)
                    if alias_n:
                        cat_map[alias_n] = canonical_n

        result[cat] = cat_map

    return result


def flatten_candidate_keywords(new_keywords_data: Dict[str, Any]) -> Dict[str, List[str]]:
    result: Dict[str, List[str]] = {}

    source = new_keywords_data
    if "categories" in new_keywords_data and isinstance(new_keywords_data["categories"], dict):
        source = new_keywords_data["categories"]

    for cat, value in source.items():
        if cat in ("meta", "summary", "generated_at", "all_keywords"):
            continue

        items: List[str] = []

        if isinstance(value, list):
            items = [normalize_text(v) for v in value if normalize_text(v)]

        elif isinstance(value, dict):
            if isinstance(value.get("keywords"), list):
                items = [normalize_text(v) for v in value["keywords"] if normalize_text(v)]
            elif isinstance(value.get("items"), list):
                items = [normalize_text(v) for v in value["items"] if normalize_text(v)]
            else:
                items = [normalize_text(k) for k in value.keys() if normalize_text(k)]

        if items:
            result[cat] = unique_keep_order(items)

    return result


# =========================
# canonical normalize
# =========================
def build_base_canonical_set(
    base_keywords: Dict[str, Set[str]],
    alias_map: Dict[str, Dict[str, str]],
) -> Dict[str, Set[str]]:
    result: Dict[str, Set[str]] = {}

    categories = set(base_keywords.keys()) | set(alias_map.keys())
    for cat in categories:
        cat_set: Set[str] = set()

        for kw in base_keywords.get(cat, set()):
            kw_n = normalize_text(kw)
            if not kw_n:
                continue
            cat_set.add(alias_map.get(cat, {}).get(kw_n, kw_n))

        for raw_kw, canonical in alias_map.get(cat, {}).items():
            if canonical:
                cat_set.add(canonical)

        result[cat] = cat_set

    return result


def canonicalize_candidates(
    candidate_keywords: Dict[str, List[str]],
    alias_map: Dict[str, Dict[str, str]],
) -> Dict[str, List[str]]:
    result: Dict[str, List[str]] = {}
    for cat, items in candidate_keywords.items():
        cat_alias = alias_map.get(cat, {})
        canonical_items = []
        for kw in items:
            kw_n = normalize_text(kw)
            if not kw_n:
                continue
            canonical_items.append(cat_alias.get(kw_n, kw_n))
        result[cat] = unique_keep_order(canonical_items)
    return result


# =========================
# 신규 키워드 비교
# =========================
def compare_with_base(
    current_canonical: Dict[str, List[str]],
    base_canonical_set: Dict[str, Set[str]],
) -> Dict[str, List[str]]:
    result: Dict[str, List[str]] = {}
    for cat, items in current_canonical.items():
        base_set = base_canonical_set.get(cat, set())
        new_items = [kw for kw in items if kw not in base_set]
        if new_items:
            result[cat] = unique_keep_order(new_items)
    return result


def compare_with_previous(
    current_new_only: Dict[str, List[str]],
    previous_new_only: Dict[str, List[str]],
) -> Dict[str, List[str]]:
    result: Dict[str, List[str]] = {}
    for cat, items in current_new_only.items():
        prev_set = set(previous_new_only.get(cat, []))
        recurring = [kw for kw in items if kw in prev_set]
        if recurring:
            result[cat] = unique_keep_order(recurring)
    return result


def count_total(mapping: Dict[str, List[str]]) -> int:
    return sum(len(v) for v in mapping.values())


# =========================
# retrain 조건
# =========================
def compute_trigger_score(
    current_new_only: Dict[str, List[str]],
    recurring_only: Dict[str, List[str]],
) -> int:
    weights = {
        "menu": 3,
        "taste": 2,
        "texture": 2,
        "topping": 1,
        "ingredient": 1,
        "store": 1,
        "style": 1,
        "shape": 1,
        "size": 1,
        "mood": 1,
        "region": 1,
        "event": 1,
    }

    score = 0
    for cat, items in current_new_only.items():
        score += len(items) * weights.get(cat, 1)

    recurring_bonus = count_total(recurring_only) * 2
    score += recurring_bonus
    return score


def decide_should_retrain(
    current_new_only: Dict[str, List[str]],
    recurring_only: Dict[str, List[str]],
    trigger_score: int,
    min_total_new: int,
    min_menu_new: int,
    min_trigger_score: int,
    require_hash_change: bool,
    current_hash: str,
    previous_hash: str,
) -> Tuple[bool, List[str]]:
    reasons: List[str] = []

    total_new = count_total(current_new_only)
    menu_new = len(current_new_only.get("menu", []))
    recurring_count = count_total(recurring_only)

    if require_hash_change and current_hash == previous_hash:
        return False, ["new_keyword 결과 hash가 이전과 동일함"]

    if menu_new >= min_menu_new:
        reasons.append(f"menu 신규 키워드 {menu_new}개 >= 기준 {min_menu_new}")

    if total_new >= min_total_new:
        reasons.append(f"전체 신규 키워드 {total_new}개 >= 기준 {min_total_new}")

    if recurring_count > 0:
        reasons.append(f"이전 실행에도 등장한 반복 신규 키워드 {recurring_count}개 존재")

    if trigger_score >= min_trigger_score:
        reasons.append(f"trigger_score {trigger_score} >= 기준 {min_trigger_score}")

    should_retrain = len(reasons) > 0
    return should_retrain, reasons


# =========================
# 메인 로직
# =========================
def run_detection(args: argparse.Namespace) -> DetectSummary:
    timestamp = now_str()

    base_keywords_path = Path(args.base_keywords)
    alias_keywords_path = Path(args.alias_keywords)
    new_keywords_output = Path(args.new_keywords_output)

    state_dir = Path(args.state_dir)
    report_dir = Path(args.report_dir)
    log_file = Path(args.log_file)

    ensure_dir(state_dir)
    ensure_dir(report_dir)
    ensure_dir(log_file.parent)
    ensure_dir(new_keywords_output.parent)

    logger = setup_logger(log_file)

    last_state_path = get_last_keyword_state_path(state_dir)
    retrain_request_path = get_retrain_request_path(state_dir)
    report_path = report_dir / f"detect_keywords_report_{timestamp}.json"

    logger.info("===== detect_new_keywords 시작 =====")

    extract_ran = False
    extract_return_code: Optional[int] = None

    try:
        if args.run_extract:
            extract_script = Path(args.extract_script)
            if not extract_script.exists():
                raise FileNotFoundError(f"extract script not found: {extract_script}")

            extra_args = []
            if args.extract_extra_args:
                extra_args = args.extract_extra_args

            extract_ran = True
            extract_return_code, _ = run_extract_script(
                logger=logger,
                extract_script=extract_script,
                python_bin=args.python_bin,
                new_keywords_output=new_keywords_output,
                extra_args=extra_args,
            )

            if extract_return_code != 0:
                raise RuntimeError(f"extract_new_keyword.py failed with code={extract_return_code}")

        if not new_keywords_output.exists():
            raise FileNotFoundError(f"new keywords output not found: {new_keywords_output}")

        # latest snapshot 유지 + timestamped snapshot 복사
        versioned_new_keywords_path = new_keywords_output.parent / f"new_keyword_{timestamp}.json"
        shutil.copyfile(new_keywords_output, versioned_new_keywords_path)
        logger.info("신규 키워드 결과 snapshot 저장: %s", versioned_new_keywords_path)

        current_raw = read_json(new_keywords_output, default={})
        previous_state = load_last_keyword_state(state_dir=state_dir)

        previous_hash = str(previous_state.get("current_hash", ""))
        previous_new_only = previous_state.get("current_new_only", {})
        if not isinstance(previous_new_only, dict):
            previous_new_only = {}

        base_keywords = load_base_keywords(base_keywords_path)
        alias_map = load_alias_keywords(alias_keywords_path)

        base_canonical_set = build_base_canonical_set(base_keywords, alias_map)
        current_candidates = flatten_candidate_keywords(current_raw)
        current_canonical = canonicalize_candidates(current_candidates, alias_map)
        current_new_only = compare_with_base(current_canonical, base_canonical_set)
        recurring_only = compare_with_previous(current_new_only, previous_new_only)

        current_hash = stable_hash(current_raw)

        trigger_score = compute_trigger_score(
            current_new_only=current_new_only,
            recurring_only=recurring_only,
        )

        should_retrain, retrain_reason = decide_should_retrain(
            current_new_only=current_new_only,
            recurring_only=recurring_only,
            trigger_score=trigger_score,
            min_total_new=args.min_total_new,
            min_menu_new=args.min_menu_new,
            min_trigger_score=args.min_trigger_score,
            require_hash_change=not args.allow_same_hash,
            current_hash=current_hash,
            previous_hash=previous_hash,
        )

        current_candidate_count = count_total(current_candidates)
        current_candidate_unique_count = count_total(current_canonical)
        current_new_count = count_total(current_new_only)
        recurring_count = count_total(recurring_only)

        by_category_new_count = {cat: len(items) for cat, items in current_new_only.items()}
        by_category_recurring_count = {cat: len(items) for cat, items in recurring_only.items()}

        # retrain_request 생성
        retrain_request_written_path: Optional[str] = None
        if should_retrain:
            request_payload = {
                "requested_at": now_iso(),
                "reason": retrain_reason,
                "trigger_score": trigger_score,
                "current_hash": current_hash,
                "previous_hash": previous_hash,
                "new_keywords_output": str(new_keywords_output),
                "versioned_new_keywords_path": str(versioned_new_keywords_path),
                "current_new_only": current_new_only,
                "recurring_only": recurring_only,
                "by_category_new_count": by_category_new_count,
                "by_category_recurring_count": by_category_recurring_count,
            }
            save_retrain_request(request_payload, state_dir=state_dir)
            retrain_request_written_path = str(retrain_request_path)
            logger.info("retrain_request 생성됨: %s", retrain_request_path)
        else:
            logger.info("재학습 조건 미충족. retrain_request 생성하지 않음")

        # state 저장
        state_payload = {
            "last_detected_at": now_iso(),
            "current_hash": current_hash,
            "previous_hash": previous_hash,
            "new_keywords_output": str(new_keywords_output),
            "versioned_new_keywords_path": str(versioned_new_keywords_path),
            "base_canonical_count": sum(len(v) for v in base_canonical_set.values()),
            "current_candidates": current_candidates,
            "current_canonical": current_canonical,
            "current_new_only": current_new_only,
            "recurring_only": recurring_only,
            "trigger_score": trigger_score,
            "should_retrain": should_retrain,
            "retrain_reason": retrain_reason,
        }
        save_last_keyword_state(state_payload, state_dir=state_dir)

        summary = DetectSummary(
            success=True,
            detected_at=now_iso(),
            extract_ran=extract_ran,
            extract_return_code=extract_return_code,
            new_keywords_output=str(new_keywords_output),
            base_keywords_path=str(base_keywords_path),
            alias_keywords_path=str(alias_keywords_path),
            state_path=str(last_state_path),
            report_path=str(report_path),
            current_hash=current_hash,
            previous_hash=previous_hash,
            base_canonical_count=sum(len(v) for v in base_canonical_set.values()),
            current_candidate_count=current_candidate_count,
            current_candidate_unique_count=current_candidate_unique_count,
            current_new_count=current_new_count,
            recurring_count=recurring_count,
            by_category_new_count=by_category_new_count,
            by_category_recurring_count=by_category_recurring_count,
            trigger_score=trigger_score,
            should_retrain=should_retrain,
            retrain_reason=retrain_reason,
            retrain_request_path=retrain_request_written_path,
            error=None,
        )

        write_json(report_path, asdict(summary))

        logger.info("current_candidate_count=%d", current_candidate_count)
        logger.info("current_candidate_unique_count=%d", current_candidate_unique_count)
        logger.info("current_new_count=%d", current_new_count)
        logger.info("recurring_count=%d", recurring_count)
        logger.info("trigger_score=%d", trigger_score)
        logger.info("should_retrain=%s", should_retrain)
        logger.info("===== detect_new_keywords 종료 =====")

        return summary

    except Exception as e:
        logger.exception("detect_new_keywords 실행 중 오류 발생")

        summary = DetectSummary(
            success=False,
            detected_at=now_iso(),
            extract_ran=extract_ran,
            extract_return_code=extract_return_code,
            new_keywords_output=str(new_keywords_output),
            base_keywords_path=str(base_keywords_path),
            alias_keywords_path=str(alias_keywords_path),
            state_path=str(last_state_path),
            report_path=str(report_path),
            current_hash="",
            previous_hash="",
            base_canonical_count=0,
            current_candidate_count=0,
            current_candidate_unique_count=0,
            current_new_count=0,
            recurring_count=0,
            by_category_new_count={},
            by_category_recurring_count={},
            trigger_score=0,
            should_retrain=False,
            retrain_reason=[],
            retrain_request_path=None,
            error=str(e),
        )
        write_json(report_path, asdict(summary))
        return summary


# =========================
# CLI
# =========================
def build_argparser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="신규 키워드 탐지 및 재학습 요청 생성")

    parser.add_argument("--run_extract", action="store_true", help="extract_new_keyword.py를 먼저 실행")
    parser.add_argument("--extract_script", type=str, default="scripts/extract_new_keyword.py")
    parser.add_argument("--python_bin", type=str, default=sys.executable)
    parser.add_argument(
        "--extract_extra_args",
        nargs="*",
        default=[],
        help="extract script에 그대로 전달할 추가 인자들",
    )

    parser.add_argument("--base_keywords", type=str, default="artifacts/keywords/base_keywords.json")
    parser.add_argument("--alias_keywords", type=str, default="artifacts/keywords/alias_keywords.json")
    parser.add_argument("--new_keywords_output", type=str, default="artifacts/keywords/new_keyword.json")

    parser.add_argument("--state_dir", type=str, default="state")
    parser.add_argument("--report_dir", type=str, default="artifacts/reports/retrain")
    parser.add_argument("--log_file", type=str, default="artifacts/logs/detect_new_keywords.log")

    # retrain 조건
    parser.add_argument("--min_total_new", type=int, default=3, help="전체 신규 canonical 최소 개수")
    parser.add_argument("--min_menu_new", type=int, default=2, help="menu 신규 canonical 최소 개수")
    parser.add_argument("--min_trigger_score", type=int, default=6, help="trigger score 기준")
    parser.add_argument(
        "--allow_same_hash",
        action="store_true",
        help="이전과 동일 hash여도 규칙만 만족하면 retrain 허용",
    )

    return parser


def main() -> None:
    parser = build_argparser()
    args = parser.parse_args()

    summary = run_detection(args)

    if summary.success:
        print("\n detect_new_keywords 성공")
        print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
        sys.exit(0)
    else:
        print("\n detect_new_keywords 실패")
        print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
        sys.exit(1)


if __name__ == "__main__":
    main()