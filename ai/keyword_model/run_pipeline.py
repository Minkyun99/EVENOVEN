# run_pipeline.py
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


def detect_project_root() -> Path:
    file_path = Path(__file__).resolve()

    candidates = [
        file_path.parent,
        file_path.parent.parent,
        Path.cwd().resolve(),
    ]

    for c in candidates:
        if (c / "jobs").exists() and (c / "scripts").exists():
            return c

    return file_path.parent


PROJECT_ROOT = detect_project_root()


try:
    from utils.state_manager import (
        load_last_batch_state,
        get_retrain_request_path,
        load_retrain_request,
    )
except Exception:
    def _state_base(state_dir: str | Path | None = None) -> Path:
        p = Path("state") if state_dir is None else Path(state_dir)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        return p.resolve()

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

    def load_last_batch_state(state_dir: str | Path | None = None) -> Dict[str, Any]:
        return _read_json(_state_base(state_dir) / "last_batch_state.json", default={})

    def get_retrain_request_path(state_dir: str | Path | None = None) -> Path:
        return _state_base(state_dir) / "retrain_request.json"

    def load_retrain_request(state_dir: str | Path | None = None) -> Dict[str, Any]:
        return _read_json(get_retrain_request_path(state_dir), default={})


@dataclass
class StepResult:
    name: str
    success: bool
    return_code: int
    command: List[str]
    stdout_tail: Optional[str] = None
    stderr_tail: Optional[str] = None
    error: Optional[str] = None


@dataclass
class PipelineCycleSummary:
    success: bool
    started_at: str
    finished_at: str
    cycle_id: str
    triggered_by_new_batch: bool
    previous_latest_batch: Optional[str]
    current_latest_batch: Optional[str]
    retrain_requested: bool
    steps: List[Dict[str, Any]]
    used_checkpoint_path: Optional[str]
    report_path: str
    error: Optional[str] = None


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


def tail_text(text: str, max_lines: int = 80) -> str:
    lines = (text or "").splitlines()
    if len(lines) <= max_lines:
        return "\n".join(lines)
    return "\n".join(lines[-max_lines:])


def setup_logger(log_file: Path) -> logging.Logger:
    ensure_dir(log_file.parent)
    logger = logging.getLogger("run_pipeline")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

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


def validate_python_bin(path_str: str | Path) -> Path:
    p = to_abs(path_str)
    if not p.exists():
        raise FileNotFoundError(f"python_bin을 찾을 수 없습니다: {p}")
    return p


def validate_script_path(path_str: str | Path, label: str) -> Path:
    p = to_abs(path_str)
    if not p.exists():
        raise FileNotFoundError(f"{label} 스크립트를 찾을 수 없습니다: {p}")
    if not p.is_file():
        raise FileNotFoundError(f"{label} 경로가 파일이 아닙니다: {p}")
    return p


def run_command(logger: logging.Logger, name: str, cmd: List[str]) -> StepResult:
    logger.info("[%s] 실행: %s", name, " ".join(cmd))
    try:
        completed = subprocess.run(
            cmd,
            cwd=str(PROJECT_ROOT),
            text=True,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
    except Exception as e:
        logger.exception("[%s] subprocess 실행 실패", name)
        return StepResult(
            name=name,
            success=False,
            return_code=-1,
            command=cmd,
            error=str(e),
        )

    stdout_tail = tail_text(completed.stdout or "")
    stderr_tail = tail_text(completed.stderr or "")

    if stdout_tail:
        logger.info("[%s] stdout\n%s", name, stdout_tail)
    else:
        logger.info("[%s] stdout: (empty)", name)

    if stderr_tail:
        logger.warning("[%s] stderr\n%s", name, stderr_tail)

    return StepResult(
        name=name,
        success=(completed.returncode == 0),
        return_code=completed.returncode,
        command=cmd,
        stdout_tail=stdout_tail or None,
        stderr_tail=stderr_tail or None,
    )


def latest_batch_id_from_state(state: Dict[str, Any]) -> Optional[str]:
    batch_ids = state.get("last_batch_ids") or []
    if isinstance(batch_ids, list) and batch_ids:
        return str(batch_ids[0])
    return None


def latest_raw_input_from_state(state: Dict[str, Any], default_raw_input: str) -> str:
    path = state.get("latest_output_path")
    if isinstance(path, str) and path.strip():
        p = Path(path)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        return str(p.resolve())
    return str(to_abs(default_raw_input))


def build_sync_cmd(args: argparse.Namespace, logger: logging.Logger) -> List[str]:
    python_bin = validate_python_bin(args.python_bin)
    sync_script = validate_script_path(args.sync_script, "01_sync_reviews_from_bq")
    logger.info("[01_sync_reviews_from_bq] resolved script path=%s", sync_script)

    cmd = [
        str(python_bin),
        str(sync_script),
        "--project_id", args.project_id,
        "--dataset", args.dataset,
        "--review_table", args.review_table,
        "--meta_table", args.meta_table,
        "--limit_batches", str(args.limit_batches),
        "--output_dir", args.raw_output_dir,
        "--state_dir", args.state_dir,
        "--report_dir", args.sync_report_dir,
        "--log_file", args.sync_log_file,
    ]
    if args.credentials:
        cmd.extend(["--credentials", args.credentials])
    return cmd


def build_detect_cmd(args: argparse.Namespace, logger: logging.Logger) -> List[str]:
    python_bin = validate_python_bin(args.python_bin)
    detect_script = validate_script_path(args.detect_script, "02_detect_new_keywords")
    logger.info("[02_detect_new_keywords] resolved script path=%s", detect_script)

    cmd = [
        str(python_bin),
        str(detect_script),
        "--base_keywords", args.base_keywords,
        "--alias_keywords", args.alias_keywords,
        "--new_keywords_output", args.new_keywords_output,
        "--state_dir", args.state_dir,
        "--report_dir", args.detect_report_dir,
        "--log_file", args.detect_log_file,
    ]
    if args.run_extract:
        cmd.append("--run_extract")
        cmd.extend(["--extract_script", args.extract_script])
        if args.extract_extra_args:
            cmd.extend(["--extract_extra_args", *args.extract_extra_args])
    return cmd


def build_retrain_cmd(args: argparse.Namespace, logger: logging.Logger) -> List[str]:
    python_bin = validate_python_bin(args.python_bin)
    retrain_script = validate_script_path(args.retrain_script, "03_run_retraining")
    logger.info("[03_run_retraining] resolved script path=%s", retrain_script)

    cmd = [
        str(python_bin),
        str(retrain_script),
        "--rebuild_script", args.rebuild_script,
        "--train_script", args.train_script,
        "--raw_input", args.raw_input,
        "--base_keywords", args.base_keywords,
        "--alias_keywords", args.alias_keywords,
        "--new_keywords_fallback", args.new_keywords_fallback,
        "--state_dir", args.state_dir,
        "--train_runs_dir", args.train_runs_dir,
        "--candidate_dir", args.candidate_dir,
        "--report_dir", args.retrain_report_dir,
        "--log_file", args.retrain_log_file,
        "--candidate_checkpoint_name", args.candidate_checkpoint_name,
        "--min_label_freq", str(args.min_label_freq),
        "--sampler_alpha", str(args.sampler_alpha),
        "--focal_gamma", str(args.focal_gamma),
        "--clear_retrain_request_on_success",
    ]
    if args.save_metrics_json:
        cmd.append("--save_metrics_json")
    if args.init_checkpoint:
        cmd.extend(["--init_checkpoint", args.init_checkpoint])
    if args.disable_group_split:
        cmd.append("--disable_group_split")
    if args.disable_weighted_sampler:
        cmd.append("--disable_weighted_sampler")
    if args.disable_focal_loss:
        cmd.append("--disable_focal_loss")
    if args.rebuild_extra_args:
        cmd.extend(["--rebuild_extra_args", *args.rebuild_extra_args])
    if args.train_extra_args:
        cmd.extend(["--train_extra_args", *args.train_extra_args])
    return cmd


def build_promote_cmd(args: argparse.Namespace, logger: logging.Logger) -> List[str]:
    python_bin = validate_python_bin(args.python_bin)
    promote_script = validate_script_path(args.promote_script, "04_promote_model")
    logger.info("[04_promote_model] resolved script path=%s", promote_script)

    cmd = [
        str(python_bin),
        str(promote_script),
        "--state_dir", args.state_dir,
        "--production_dir", args.production_dir,
        "--archive_dir", args.archive_dir,
        "--report_dir", args.promote_report_dir,
        "--log_file", args.promote_log_file,
        "--min_candidate_macro_f1", str(args.min_candidate_macro_f1),
        "--max_macro_drop", str(args.max_macro_drop),
        "--model_script_path", args.train_script,
        "--raw_input", args.raw_input,
        "--base_keywords_path", args.base_keywords,
        "--new_keywords_path", args.new_keywords_runtime,
        "--alias_keywords_path", args.alias_keywords,
    ]
    if args.allow_promote_without_production:
        cmd.append("--allow_promote_without_production")
    if args.use_micro_as_tiebreaker:
        cmd.append("--use_micro_as_tiebreaker")
    if args.require_candidate_checkpoint:
        cmd.append("--require_candidate_checkpoint")
    if args.merge_new_into_base_on_promote:
        cmd.append("--merge_new_into_base_on_promote")
    if args.delete_new_keyword_on_promote:
        cmd.append("--delete_new_keyword_on_promote")
    if args.enable_keywords_results_upload_from_promote:
        cmd.append("--enable_keywords_results_upload")
        cmd.extend(["--gcs_project_id", args.project_id, "--gcs_bucket_name", args.bucket_name])
    return cmd


def build_infer_cmd(args: argparse.Namespace, checkpoint_path: str, raw_input_path: str, logger: logging.Logger) -> List[str]:
    python_bin = validate_python_bin(args.python_bin)
    infer_script = validate_script_path(args.infer_script, "05_run_keyword_inference_and_upload")
    logger.info("[05_run_keyword_inference_and_upload] resolved script path=%s", infer_script)

    cmd = [
        str(python_bin),
        str(infer_script),
        "--project_id", args.project_id,
        "--bucket_name", args.bucket_name,
        "--task_name", args.task_name,
        "--checkpoint_path", checkpoint_path,
        "--raw_input", raw_input_path,
        "--base_keywords_path", args.base_keywords,
        "--new_keywords_path", args.new_keywords_runtime,
        "--alias_keywords_path", args.alias_keywords,
        "--model_script_path", args.train_script,
        "--report_dir", args.infer_report_dir,
        "--log_file", args.infer_log_file,
        "--local_output_dir", args.local_output_dir,
        "--progress_every", str(args.progress_every),
        "--flush_every", str(args.flush_every),
    ]
    if args.credentials:
        cmd.extend(["--credentials", args.credentials])
    return cmd


def resolve_runtime_new_keywords(args: argparse.Namespace) -> str:
    req = load_retrain_request(state_dir=args.state_dir)
    path = req.get("new_keywords_path") if isinstance(req, dict) else None
    if isinstance(path, str) and path.strip():
        p = Path(path)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        return str(p.resolve())
    return args.new_keywords_fallback


def resolve_checkpoint_for_inference(args: argparse.Namespace) -> Optional[str]:
    production_ckpt = to_abs(args.production_dir) / "keyword_model.pth"
    if production_ckpt.exists():
        return str(production_ckpt)

    candidate_ckpt = to_abs(args.candidate_dir) / args.candidate_checkpoint_name
    if candidate_ckpt.exists():
        return str(candidate_ckpt)

    if args.init_checkpoint:
        init_ckpt = to_abs(args.init_checkpoint)
        if init_ckpt.exists():
            return str(init_ckpt)

    return None


def run_cycle(args: argparse.Namespace, logger: logging.Logger) -> PipelineCycleSummary:
    cycle_id = now_str()
    started_at = now_iso()
    cycle_report_path = to_abs(args.pipeline_report_dir) / f"pipeline_cycle_{cycle_id}.json"
    ensure_dir(cycle_report_path.parent)

    steps: List[StepResult] = []
    previous_state = load_last_batch_state(state_dir=args.state_dir)
    previous_latest_batch = latest_batch_id_from_state(previous_state)

    triggered_by_new_batch = False
    current_latest_batch: Optional[str] = None
    retrain_requested = False
    used_checkpoint_path: Optional[str] = None

    try:
        sync_result = run_command(logger, "01_sync_reviews_from_bq", build_sync_cmd(args, logger))
        steps.append(sync_result)
        if not sync_result.success:
            raise RuntimeError("01_sync_reviews_from_bq 실패")

        current_state = load_last_batch_state(state_dir=args.state_dir)
        current_latest_batch = latest_batch_id_from_state(current_state)
        triggered_by_new_batch = current_latest_batch != previous_latest_batch

        logger.info(
            "배치 비교 | previous_latest_batch=%s | current_latest_batch=%s | changed=%s",
            previous_latest_batch,
            current_latest_batch,
            triggered_by_new_batch,
        )

        if not triggered_by_new_batch:
            summary = PipelineCycleSummary(
                success=True,
                started_at=started_at,
                finished_at=now_iso(),
                cycle_id=cycle_id,
                triggered_by_new_batch=False,
                previous_latest_batch=previous_latest_batch,
                current_latest_batch=current_latest_batch,
                retrain_requested=False,
                steps=[asdict(s) for s in steps],
                used_checkpoint_path=None,
                report_path=str(cycle_report_path),
                error=None,
            )
            write_json(cycle_report_path, asdict(summary))
            return summary

        args.raw_input = latest_raw_input_from_state(current_state, args.raw_input)
        args.new_keywords_runtime = resolve_runtime_new_keywords(args)

        detect_result = run_command(logger, "02_detect_new_keywords", build_detect_cmd(args, logger))
        steps.append(detect_result)
        if not detect_result.success:
            raise RuntimeError("02_detect_new_keywords 실패")

        retrain_request_path = get_retrain_request_path(args.state_dir)
        retrain_requested = retrain_request_path.exists()
        logger.info("retrain_request 존재 여부: %s | path=%s", retrain_requested, retrain_request_path)

        if retrain_requested:
            retrain_result = run_command(logger, "03_run_retraining", build_retrain_cmd(args, logger))
            steps.append(retrain_result)
            if not retrain_result.success:
                raise RuntimeError("03_run_retraining 실패")

            args.new_keywords_runtime = args.new_keywords_fallback

            promote_result = run_command(logger, "04_promote_model", build_promote_cmd(args, logger))
            steps.append(promote_result)
            if not promote_result.success:
                raise RuntimeError("04_promote_model 실패")
        else:
            logger.info("신규 배치는 감지되었지만 retrain_request가 없어 재학습/승격은 건너뜁니다.")

        used_checkpoint_path = resolve_checkpoint_for_inference(args)
        if not used_checkpoint_path:
            raise FileNotFoundError("추론에 사용할 checkpoint를 찾지 못했습니다.")

        infer_result = run_command(
            logger,
            "05_run_keyword_inference_and_upload",
            build_infer_cmd(args, used_checkpoint_path, args.raw_input, logger),
        )
        steps.append(infer_result)
        if not infer_result.success:
            raise RuntimeError("05_run_keyword_inference_and_upload 실패")

        summary = PipelineCycleSummary(
            success=True,
            started_at=started_at,
            finished_at=now_iso(),
            cycle_id=cycle_id,
            triggered_by_new_batch=True,
            previous_latest_batch=previous_latest_batch,
            current_latest_batch=current_latest_batch,
            retrain_requested=retrain_requested,
            steps=[asdict(s) for s in steps],
            used_checkpoint_path=used_checkpoint_path,
            report_path=str(cycle_report_path),
            error=None,
        )
        write_json(cycle_report_path, asdict(summary))
        return summary

    except Exception as e:
        logger.exception("pipeline cycle 실행 실패")
        summary = PipelineCycleSummary(
            success=False,
            started_at=started_at,
            finished_at=now_iso(),
            cycle_id=cycle_id,
            triggered_by_new_batch=triggered_by_new_batch,
            previous_latest_batch=previous_latest_batch,
            current_latest_batch=current_latest_batch,
            retrain_requested=retrain_requested,
            steps=[asdict(s) for s in steps],
            used_checkpoint_path=used_checkpoint_path,
            report_path=str(cycle_report_path),
            error=str(e),
        )
        write_json(cycle_report_path, asdict(summary))
        return summary


def build_argparser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="새 배치 감지 시 jobs를 순서대로 실행하는 파이프라인 러너")

    parser.add_argument("--python_bin", type=str, default=sys.executable)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--poll_seconds", type=int, default=300)

    parser.add_argument("--sync_script", type=str, default="jobs/01_sync_reviews_from_bq.py")
    parser.add_argument("--detect_script", type=str, default="jobs/02_detect_new_keywords.py")
    parser.add_argument("--retrain_script", type=str, default="jobs/03_run_retraining.py")
    parser.add_argument("--promote_script", type=str, default="jobs/04_promote_model.py")
    parser.add_argument("--infer_script", type=str, default="jobs/05_run_keyword_inference_and_upload.py")
    parser.add_argument("--extract_script", type=str, default="scripts/extract_new_keyword.py")
    parser.add_argument("--rebuild_script", type=str, default="scripts/rebuild_train_from_reviews.py")
    parser.add_argument("--train_script", type=str, default="scripts/model3.py")

    parser.add_argument("--project_id", type=str, default="evenoven")
    parser.add_argument("--dataset", type=str, default="evenoven_dataset")
    parser.add_argument("--review_table", type=str, default="bakery_review")
    parser.add_argument("--meta_table", type=str, default="bakery_meta_history")
    parser.add_argument("--limit_batches", type=int, default=100)
    parser.add_argument("--bucket_name", type=str, default="evenoven-crawler")
    parser.add_argument("--task_name", type=str, default="keywords")
    parser.add_argument("--credentials", type=str, default="")

    parser.add_argument("--state_dir", type=str, default="state")
    parser.add_argument("--raw_output_dir", type=str, default="data/raw")
    parser.add_argument("--raw_input", type=str, default="data/raw/bakery_reviews_latest.jsonl")
    parser.add_argument("--base_keywords", type=str, default="artifacts/keywords/base_keywords.json")
    parser.add_argument("--alias_keywords", type=str, default="artifacts/keywords/alias_keywords.json")
    parser.add_argument("--new_keywords_output", type=str, default="artifacts/keywords/new_keyword_latest.json")
    parser.add_argument("--new_keywords_fallback", type=str, default="artifacts/keywords/new_keyword.json")

    parser.add_argument("--train_runs_dir", type=str, default="data/train_runs")
    parser.add_argument("--candidate_dir", type=str, default="models/candidates")
    parser.add_argument("--candidate_checkpoint_name", type=str, default="keyword_model_candidate.pth")
    parser.add_argument("--production_dir", type=str, default="models/production")
    parser.add_argument("--archive_dir", type=str, default="models/archive")
    parser.add_argument("--local_output_dir", type=str, default="artifacts/outputs/keywords")

    parser.add_argument("--pipeline_report_dir", type=str, default="artifacts/reports/pipeline")
    parser.add_argument("--pipeline_log_file", type=str, default="artifacts/logs/run_pipeline.log")
    parser.add_argument("--sync_report_dir", type=str, default="artifacts/reports/sync")
    parser.add_argument("--detect_report_dir", type=str, default="artifacts/reports/detect")
    parser.add_argument("--retrain_report_dir", type=str, default="artifacts/reports/retrain")
    parser.add_argument("--promote_report_dir", type=str, default="artifacts/reports/evaluation")
    parser.add_argument("--infer_report_dir", type=str, default="artifacts/reports/inference")
    parser.add_argument("--sync_log_file", type=str, default="artifacts/logs/sync_reviews.log")
    parser.add_argument("--detect_log_file", type=str, default="artifacts/logs/detect_new_keywords.log")
    parser.add_argument("--retrain_log_file", type=str, default="artifacts/logs/run_retraining.log")
    parser.add_argument("--promote_log_file", type=str, default="artifacts/logs/promote_model.log")
    parser.add_argument("--infer_log_file", type=str, default="artifacts/logs/run_keyword_inference_and_upload.log")

    parser.add_argument("--run_extract", action="store_true")
    parser.add_argument("--extract_extra_args", nargs="*", default=[])
    parser.add_argument("--rebuild_extra_args", nargs="*", default=[])
    parser.add_argument("--train_extra_args", nargs="*", default=[])

    parser.add_argument("--init_checkpoint", type=str, default="")
    parser.add_argument("--min_label_freq", type=int, default=3)
    parser.add_argument("--save_metrics_json", action="store_true")
    parser.add_argument("--disable_group_split", action="store_true")
    parser.add_argument("--disable_weighted_sampler", action="store_true")
    parser.add_argument("--sampler_alpha", type=float, default=0.5)
    parser.add_argument("--disable_focal_loss", action="store_true")
    parser.add_argument("--focal_gamma", type=float, default=1.5)

    parser.add_argument("--min_candidate_macro_f1", type=float, default=0.0)
    parser.add_argument("--max_macro_drop", type=float, default=0.01)
    parser.add_argument("--allow_promote_without_production", action="store_true")
    parser.add_argument("--use_micro_as_tiebreaker", action="store_true")
    parser.add_argument("--require_candidate_checkpoint", action="store_true")
    parser.add_argument("--merge_new_into_base_on_promote", action="store_true")
    parser.add_argument("--delete_new_keyword_on_promote", action="store_true")
    parser.add_argument("--enable_keywords_results_upload_from_promote", action="store_true")

    parser.add_argument("--progress_every", type=int, default=25)
    parser.add_argument("--flush_every", type=int, default=100)
    return parser


def main() -> None:
    args = build_argparser().parse_args()
    logger = setup_logger(to_abs(args.pipeline_log_file))

    logger.info("===== run_pipeline 시작 =====")
    logger.info("PROJECT_ROOT=%s", PROJECT_ROOT)
    logger.info("once=%s | poll_seconds=%s", args.once, args.poll_seconds)

    required_scripts = {
        "sync_script": args.sync_script,
        "detect_script": args.detect_script,
        "retrain_script": args.retrain_script,
        "promote_script": args.promote_script,
        "infer_script": args.infer_script,
        "extract_script": args.extract_script,
        "rebuild_script": args.rebuild_script,
        "train_script": args.train_script,
    }
    for key, rel_path in required_scripts.items():
        abs_path = to_abs(rel_path)
        logger.info("%s=%s", key, abs_path)
        if not abs_path.exists():
            raise FileNotFoundError(f"{key} 파일을 찾을 수 없습니다: {abs_path}")

    cycle_no = 0
    while True:
        cycle_no += 1
        logger.info("pipeline cycle #%d 시작", cycle_no)

        summary = run_cycle(args, logger)

        if summary.success:
            logger.info("pipeline cycle 성공 | report=%s", summary.report_path)
        else:
            logger.error("pipeline cycle 실패 | report=%s | error=%s", summary.report_path, summary.error)

        if args.once:
            break

        logger.info("다음 poll까지 대기 | %s초", args.poll_seconds)
        time.sleep(max(args.poll_seconds, 1))


if __name__ == "__main__":
    main()
