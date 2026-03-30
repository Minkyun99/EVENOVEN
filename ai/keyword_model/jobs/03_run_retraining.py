# jobs/03_run_retraining.py
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent


# =========================
# state manager import
# =========================
try:
    from utils.state_manager import (
        load_retrain_request,
        save_last_train_state,
        delete_retrain_request,
        acquire_lock,
        release_lock,
        get_retrain_request_path,
        get_last_train_state_path,
        get_pipeline_lock_path,
    )
except Exception:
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

    def get_retrain_request_path(state_dir: str | Path | None = None) -> Path:
        return _state_base(state_dir) / "retrain_request.json"

    def get_last_train_state_path(state_dir: str | Path | None = None) -> Path:
        return _state_base(state_dir) / "last_train_state.json"

    def get_pipeline_lock_path(state_dir: str | Path | None = None) -> Path:
        return _state_base(state_dir) / "pipeline.lock"

    def load_retrain_request(state_dir: str | Path | None = None) -> Dict[str, Any]:
        return _read_json(get_retrain_request_path(state_dir), default={})

    def save_last_train_state(payload: Dict[str, Any], state_dir: str | Path | None = None) -> Path:
        path = get_last_train_state_path(state_dir)
        _write_json(path, payload)
        return path

    def delete_retrain_request(state_dir: str | Path | None = None) -> bool:
        path = get_retrain_request_path(state_dir)
        if path.exists():
            path.unlink(missing_ok=True)
            return True
        return False

    def acquire_lock(
        state_dir: str | Path | None = None,
        extra_payload: Optional[Dict[str, Any]] = None,
    ) -> Path:
        import os
        lock_path = get_pipeline_lock_path(state_dir)
        if lock_path.exists():
            raise RuntimeError(f"lock file already exists: {lock_path}")
        payload = {
            "locked_at": datetime.now().isoformat(timespec="seconds"),
            "pid": os.getpid(),
        }
        if extra_payload:
            payload.update(extra_payload)
        _write_json(lock_path, payload)
        return lock_path

    def release_lock(state_dir: str | Path | None = None) -> bool:
        path = get_pipeline_lock_path(state_dir)
        if path.exists():
            path.unlink(missing_ok=True)
            return True
        return False


# =========================
# 데이터 클래스
# =========================
@dataclass
class RetrainSummary:
    success: bool
    started_at: str
    finished_at: str
    run_id: str

    retrain_request_path: str
    raw_input_path: str
    new_keywords_path: str

    rebuild_script: str
    train_script: str
    init_checkpoint_used: Optional[str]

    train_run_dir: str
    train_data_dir: str
    candidate_output_dir: str
    candidate_checkpoint_path: str

    rebuild_return_code: Optional[int]
    train_return_code: Optional[int]

    metrics_files: List[str]
    extracted_metrics: Dict[str, Any]

    cleared_retrain_request: bool
    report_path: str

    used_retrain_request: bool = False
    error: Optional[str] = None


# =========================
# 유틸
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


def to_abs(path_str: str | Path) -> Path:
    p = Path(path_str)
    if p.is_absolute():
        return p.resolve()
    return (PROJECT_ROOT / p).resolve()


def setup_logger(log_file: Path) -> logging.Logger:
    ensure_dir(log_file.parent)

    logger = logging.getLogger("run_retraining")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(formatter)

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(formatter)

    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


def run_command(
    logger: logging.Logger,
    cmd: List[str],
    cwd: Optional[Path] = None,
) -> Tuple[int, str, str]:
    logger.info("명령 실행: %s", " ".join(cmd))

    completed = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )

    stdout = completed.stdout.strip()
    stderr = completed.stderr.strip()

    if stdout:
        logger.info("stdout:\n%s", stdout)
    else:
        logger.info("stdout: (empty)")

    if stderr:
        logger.warning("stderr:\n%s", stderr)

    return completed.returncode, stdout, stderr


def find_metrics_files(search_dir: Path) -> List[Path]:
    if not search_dir.exists():
        return []

    patterns = [
        "*.metrics.json",
        "*metrics*.json",
        "*.val_metrics*.json",
        "*threshold*.json",
    ]

    found: List[Path] = []
    for pattern in patterns:
        found.extend(search_dir.glob(pattern))

    unique = sorted({p.resolve() for p in found})
    return [Path(p) for p in unique]


def try_extract_metric_fields(metrics_files: List[Path]) -> Dict[str, Any]:
    summary: Dict[str, Any] = {
        "macro_f1": None,
        "micro_f1": None,
        "weighted_f1": None,
        "threshold_file": None,
        "raw_files": [],
    }

    candidate_keys = {
        "macro_f1": ["macro_f1", "f1_macro", "macro/f1", "macro"],
        "micro_f1": ["micro_f1", "f1_micro", "micro/f1", "micro"],
        "weighted_f1": ["weighted_f1", "f1_weighted", "weighted/f1"],
    }

    def deep_find(obj: Any, targets: List[str]) -> Optional[Any]:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if str(k) in targets:
                    return v
                found = deep_find(v, targets)
                if found is not None:
                    return found
        elif isinstance(obj, list):
            for item in obj:
                found = deep_find(item, targets)
                if found is not None:
                    return found
        return None

    for path in metrics_files:
        summary["raw_files"].append(str(path))
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue

        lower_name = path.name.lower()
        if "threshold" in lower_name and summary["threshold_file"] is None:
            summary["threshold_file"] = str(path)

        for out_key, search_keys in candidate_keys.items():
            if summary[out_key] is None:
                val = deep_find(data, search_keys)
                if isinstance(val, (int, float)):
                    summary[out_key] = val

    return summary


def resolve_default_init_checkpoint(candidate_name: str = "keyword_model.pth") -> Optional[str]:
    production_ckpt = PROJECT_ROOT / "models" / "production" / candidate_name
    if production_ckpt.exists():
        return str(production_ckpt.resolve())
    return None


# =========================
# command builder
# =========================
def build_rebuild_command(args: argparse.Namespace, new_keywords_path: Path, train_data_dir: Path) -> List[str]:
    cmd = [
        str(to_abs(args.python_bin)),
        str(to_abs(args.rebuild_script)),
        "--base_keywords", str(to_abs(args.base_keywords)),
        "--new_keywords", str(new_keywords_path.resolve()),
        "--alias_keywords", str(to_abs(args.alias_keywords)),
        "--input_jsonl", str(to_abs(args.raw_input)),
        "--output_dir", str(train_data_dir.resolve()),
    ]

    if args.rebuild_extra_args:
        cmd.extend(args.rebuild_extra_args)

    return cmd


def build_train_command(
    args: argparse.Namespace,
    new_keywords_path: Path,
    train_data_dir: Path,
    candidate_checkpoint_path: Path,
    init_checkpoint_path: Optional[str],
) -> List[str]:
    cmd = [
        str(to_abs(args.python_bin)),
        str(to_abs(args.train_script)),
        "train",
        "--train_dir", str(train_data_dir.resolve()),
        "--base_keywords", str(to_abs(args.base_keywords)),
        "--new_keywords", str(new_keywords_path.resolve()),
        "--alias_keywords", str(to_abs(args.alias_keywords)),
        "--checkpoint", str(candidate_checkpoint_path.resolve()),
        "--min_label_freq", str(args.min_label_freq),
    ]

    if init_checkpoint_path:
        cmd.extend(["--init_checkpoint", str(to_abs(init_checkpoint_path))])

    if args.save_metrics_json:
        cmd.append("--save_metrics_json")

    if args.train_extra_args:
        cmd.extend(args.train_extra_args)

    return cmd


# =========================
# 메인 로직
# =========================
def run_retraining(args: argparse.Namespace) -> RetrainSummary:
    started_at = now_iso()
    run_id = now_str()

    state_dir = to_abs(args.state_dir)
    train_runs_dir = to_abs(args.train_runs_dir)
    candidate_root_dir = to_abs(args.candidate_dir)
    report_dir = to_abs(args.report_dir)
    log_file = to_abs(args.log_file)

    ensure_dir(state_dir)
    ensure_dir(train_runs_dir)
    ensure_dir(candidate_root_dir)
    ensure_dir(report_dir)
    ensure_dir(log_file.parent)

    logger = setup_logger(log_file)
    logger.info("===== run_retraining 시작 =====")
    logger.info("run_id=%s", run_id)

    retrain_request_path = get_retrain_request_path(state_dir)
    last_train_state_path = get_last_train_state_path(state_dir)
    lock_path = get_pipeline_lock_path(state_dir)
    report_path = report_dir / f"retrain_report_{run_id}.json"

    train_run_dir = train_runs_dir / run_id
    train_data_dir = train_run_dir / "train"
    candidate_output_dir = candidate_root_dir / run_id
    candidate_checkpoint_path = candidate_output_dir / args.candidate_checkpoint_name

    ensure_dir(train_run_dir)
    ensure_dir(train_data_dir)
    ensure_dir(candidate_output_dir)

    rebuild_return_code: Optional[int] = None
    train_return_code: Optional[int] = None
    metrics_files: List[str] = []
    extracted_metrics: Dict[str, Any] = {}
    cleared_retrain_request = False
    new_keywords_path = to_abs(args.new_keywords_fallback)
    lock_acquired = False
    init_checkpoint_used: Optional[str] = None
    used_retrain_request = False

    try:
        retrain_request = load_retrain_request(state_dir)

        if retrain_request:
            used_retrain_request = True
            logger.info("retrain_request 사용: %s", retrain_request_path)

            request_new_keywords_path = (
                retrain_request.get("versioned_new_keywords_path")
                or retrain_request.get("new_keywords_output")
            )
            if request_new_keywords_path:
                new_keywords_path = to_abs(str(request_new_keywords_path))
        else:
            logger.warning("retrain_request.json 이 없어 fallback new_keywords 로 진행합니다.")
            retrain_request = {}
            new_keywords_path = to_abs(args.new_keywords_fallback)

        if not new_keywords_path.exists():
            raise FileNotFoundError(f"new keywords file not found: {new_keywords_path}")

        raw_input_path = to_abs(args.raw_input)
        if not raw_input_path.exists():
            raise FileNotFoundError(f"raw input file not found: {raw_input_path}")

        if args.init_checkpoint:
            init_checkpoint_used = str(to_abs(args.init_checkpoint))
        else:
            init_checkpoint_used = resolve_default_init_checkpoint("keyword_model.pth")
            if init_checkpoint_used:
                logger.info("production 모델을 init_checkpoint로 사용합니다: %s", init_checkpoint_used)
            else:
                logger.info("production 모델이 없어 cold start로 학습합니다.")

        acquire_lock(
            state_dir=state_dir,
            extra_payload={
                "run_id": run_id,
                "job": "run_retraining",
            },
        )
        lock_acquired = True
        logger.info("lock 획득: %s", lock_path)

        run_meta = {
            "run_id": run_id,
            "started_at": started_at,
            "raw_input": str(raw_input_path),
            "new_keywords_path": str(new_keywords_path),
            "used_retrain_request": used_retrain_request,
            "retrain_request_path": str(retrain_request_path),
            "train_run_dir": str(train_run_dir),
            "train_data_dir": str(train_data_dir),
            "candidate_output_dir": str(candidate_output_dir),
            "candidate_checkpoint_path": str(candidate_checkpoint_path),
            "init_checkpoint_used": init_checkpoint_used,
            "retrain_request": retrain_request,
        }
        write_json(train_run_dir / "run_meta.json", run_meta)

        rebuild_cmd = build_rebuild_command(
            args=args,
            new_keywords_path=new_keywords_path,
            train_data_dir=train_data_dir,
        )

        rebuild_return_code, rebuild_stdout, rebuild_stderr = run_command(
            logger=logger,
            cmd=rebuild_cmd,
            cwd=PROJECT_ROOT,
        )

        rebuild_log_payload = {
            "return_code": rebuild_return_code,
            "stdout": rebuild_stdout,
            "stderr": rebuild_stderr,
            "command": rebuild_cmd,
        }
        write_json(train_run_dir / "rebuild_result.json", rebuild_log_payload)

        if rebuild_return_code != 0:
            raise RuntimeError(f"rebuild failed with code={rebuild_return_code}")

        train_cmd = build_train_command(
            args=args,
            new_keywords_path=new_keywords_path,
            train_data_dir=train_data_dir,
            candidate_checkpoint_path=candidate_checkpoint_path,
            init_checkpoint_path=init_checkpoint_used,
        )

        train_return_code, train_stdout, train_stderr = run_command(
            logger=logger,
            cmd=train_cmd,
            cwd=PROJECT_ROOT,
        )

        train_log_payload = {
            "return_code": train_return_code,
            "stdout": train_stdout,
            "stderr": train_stderr,
            "command": train_cmd,
        }
        write_json(candidate_output_dir / "train_result.json", train_log_payload)

        if train_return_code != 0:
            raise RuntimeError(f"train failed with code={train_return_code}")

        if not candidate_checkpoint_path.exists():
            logger.warning("학습은 성공했지만 checkpoint 파일이 예상 경로에 없습니다: %s", candidate_checkpoint_path)

        candidate_metrics_files = find_metrics_files(candidate_output_dir)
        train_run_metrics_files = find_metrics_files(train_run_dir)
        all_metric_paths = candidate_metrics_files + [
            p for p in train_run_metrics_files if p not in candidate_metrics_files
        ]

        metrics_files = [str(p) for p in all_metric_paths]
        extracted_metrics = try_extract_metric_fields(all_metric_paths)

        candidate_meta = {
            "run_id": run_id,
            "created_at": now_iso(),
            "checkpoint_path": str(candidate_checkpoint_path),
            "init_checkpoint_used": init_checkpoint_used,
            "new_keywords_path": str(new_keywords_path),
            "used_retrain_request": used_retrain_request,
            "raw_input": str(raw_input_path),
            "train_data_dir": str(train_data_dir),
            "metrics_files": metrics_files,
            "extracted_metrics": extracted_metrics,
        }
        write_json(candidate_output_dir / "candidate_meta.json", candidate_meta)

        last_train_state = {
            "last_train_at": now_iso(),
            "run_id": run_id,
            "train_run_dir": str(train_run_dir),
            "train_data_dir": str(train_data_dir),
            "candidate_output_dir": str(candidate_output_dir),
            "candidate_checkpoint_path": str(candidate_checkpoint_path),
            "init_checkpoint_used": init_checkpoint_used,
            "new_keywords_path": str(new_keywords_path),
            "used_retrain_request": used_retrain_request,
            "retrain_request_path": str(retrain_request_path),
            "raw_input_path": str(raw_input_path),
            "metrics_files": metrics_files,
            "extracted_metrics": extracted_metrics,
            "rebuild_return_code": rebuild_return_code,
            "train_return_code": train_return_code,
        }
        save_last_train_state(last_train_state, state_dir=state_dir)

        if args.clear_retrain_request_on_success:
            if used_retrain_request:
                cleared_retrain_request = delete_retrain_request(state_dir=state_dir)
                if cleared_retrain_request:
                    logger.info("retrain_request 삭제 완료")
                else:
                    logger.info("retrain_request 삭제 대상이 없었습니다")
            else:
                logger.info("fallback 학습이므로 retrain_request 삭제는 생략합니다.")

        summary = RetrainSummary(
            success=True,
            started_at=started_at,
            finished_at=now_iso(),
            run_id=run_id,
            retrain_request_path=str(retrain_request_path),
            raw_input_path=str(raw_input_path),
            new_keywords_path=str(new_keywords_path),
            rebuild_script=str(to_abs(args.rebuild_script)),
            train_script=str(to_abs(args.train_script)),
            init_checkpoint_used=init_checkpoint_used,
            train_run_dir=str(train_run_dir),
            train_data_dir=str(train_data_dir),
            candidate_output_dir=str(candidate_output_dir),
            candidate_checkpoint_path=str(candidate_checkpoint_path),
            rebuild_return_code=rebuild_return_code,
            train_return_code=train_return_code,
            metrics_files=metrics_files,
            extracted_metrics=extracted_metrics,
            cleared_retrain_request=cleared_retrain_request,
            report_path=str(report_path),
            used_retrain_request=used_retrain_request,
            error=None,
        )

        write_json(report_path, asdict(summary))
        logger.info("last_train_state_path=%s", last_train_state_path)
        logger.info("재학습 완료")
        logger.info("candidate_output_dir=%s", candidate_output_dir)
        logger.info("candidate_checkpoint_path=%s", candidate_checkpoint_path)
        logger.info("===== run_retraining 종료 =====")

        return summary

    except Exception as e:
        logger.exception("run_retraining 실행 중 오류 발생")

        summary = RetrainSummary(
            success=False,
            started_at=started_at,
            finished_at=now_iso(),
            run_id=run_id,
            retrain_request_path=str(retrain_request_path),
            raw_input_path=str(to_abs(args.raw_input)),
            new_keywords_path=str(new_keywords_path),
            rebuild_script=str(to_abs(args.rebuild_script)),
            train_script=str(to_abs(args.train_script)),
            init_checkpoint_used=init_checkpoint_used,
            train_run_dir=str(train_run_dir),
            train_data_dir=str(train_data_dir),
            candidate_output_dir=str(candidate_output_dir),
            candidate_checkpoint_path=str(candidate_checkpoint_path),
            rebuild_return_code=rebuild_return_code,
            train_return_code=train_return_code,
            metrics_files=metrics_files,
            extracted_metrics=extracted_metrics,
            cleared_retrain_request=cleared_retrain_request,
            report_path=str(report_path),
            used_retrain_request=used_retrain_request,
            error=str(e),
        )
        write_json(report_path, asdict(summary))
        return summary

    finally:
        if lock_acquired:
            released = release_lock(state_dir=state_dir)
            if released:
                logger.info("lock 해제 완료")
            else:
                logger.warning("lock 해제 대상이 없었습니다")


# =========================
# CLI
# =========================
def build_argparser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="재학습 실행 스크립트")

    parser.add_argument("--python_bin", type=str, default=sys.executable)

    parser.add_argument("--rebuild_script", type=str, default="scripts/rebuild_train_from_reviews.py")
    parser.add_argument("--train_script", type=str, default="scripts/model3.py")

    parser.add_argument("--raw_input", type=str, default="data/raw/bakery_reviews_latest.jsonl")
    parser.add_argument("--base_keywords", type=str, default="artifacts/keywords/base_keywords.json")
    parser.add_argument("--alias_keywords", type=str, default="artifacts/keywords/alias_keywords.json")
    parser.add_argument(
        "--new_keywords_fallback",
        type=str,
        default="artifacts/keywords/new_keyword.json",
        help="retrain_request가 없을 때 사용할 fallback new_keyword 경로",
    )

    parser.add_argument("--state_dir", type=str, default="state")
    parser.add_argument("--train_runs_dir", type=str, default="data/train_runs")
    parser.add_argument("--candidate_dir", type=str, default="models/candidates")
    parser.add_argument("--report_dir", type=str, default="artifacts/reports/retrain")
    parser.add_argument("--log_file", type=str, default="artifacts/logs/run_retraining.log")

    parser.add_argument("--init_checkpoint", type=str, default="")
    parser.add_argument("--candidate_checkpoint_name", type=str, default="keyword_model_candidate.pth")
    parser.add_argument("--min_label_freq", type=int, default=3)
    parser.add_argument("--save_metrics_json", action="store_true")
    parser.add_argument("--disable_group_split", action="store_true")
    parser.add_argument("--disable_weighted_sampler", action="store_true")
    parser.add_argument("--sampler_alpha", type=float, default=0.5)
    parser.add_argument("--disable_focal_loss", action="store_true")
    parser.add_argument("--focal_gamma", type=float, default=1.5)

    parser.add_argument(
        "--rebuild_extra_args",
        nargs="*",
        default=[],
        help="rebuild 스크립트에 그대로 전달할 추가 인자",
    )
    parser.add_argument(
        "--train_extra_args",
        nargs="*",
        default=[],
        help="train 스크립트에 그대로 전달할 추가 인자",
    )

    parser.add_argument(
        "--clear_retrain_request_on_success",
        action="store_true",
        help="성공 시 retrain_request.json 삭제",
    )

    return parser


def main() -> None:
    parser = build_argparser()
    args = parser.parse_args()

    summary = run_retraining(args)

    if summary.success:
        print("\n run_retraining 성공")
        print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
        sys.exit(0)
    else:
        print("\n run_retraining 실패")
        print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
        sys.exit(1)


if __name__ == "__main__":
    main()