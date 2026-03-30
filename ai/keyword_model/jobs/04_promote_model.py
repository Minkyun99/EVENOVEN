# jobs/promote_model.py
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import shutil
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from google.cloud import storage


# =========================
# state manager import
# =========================
try:
    from utils.state_manager import load_last_train_state
except Exception:
    def load_last_train_state(state_dir: str | Path | None = None) -> Dict[str, Any]:
        base = Path(state_dir) if state_dir is not None else Path("state")
        path = base / "last_train_state.json"
        if not path.exists():
            return {}
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}


# =========================
# dataclass
# =========================
@dataclass
class PromoteSummary:
    success: bool
    promoted: bool
    started_at: str
    finished_at: str
    run_id: str

    candidate_checkpoint_path: str
    candidate_threshold_path: Optional[str]
    candidate_meta_path: Optional[str]

    production_checkpoint_path: str
    production_threshold_path: Optional[str]
    production_meta_path: str

    archived_production_dir: Optional[str]

    candidate_macro_f1: Optional[float]
    production_macro_f1: Optional[float]
    candidate_micro_f1: Optional[float]
    production_micro_f1: Optional[float]

    promotion_reason: List[str]

    uploaded_keywords_result_path: Optional[str]
    uploaded_keywords_count: int

    merged_new_keywords: bool
    merged_new_keyword_count: int
    new_keyword_deleted: bool

    report_path: str
    error: Optional[str] = None


# =========================
# common utils
# =========================
def now_str() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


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


def write_json(path: Path, data: Dict[str, Any]) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def safe_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def copy_file(src: Path, dst: Path) -> None:
    ensure_dir(dst.parent)
    shutil.copy2(src, dst)


def move_if_exists(src: Path, dst: Path) -> None:
    if src.exists():
        ensure_dir(dst.parent)
        shutil.move(str(src), str(dst))


def iter_jsonl(path: Path):
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


# =========================
# logging
# =========================
def setup_logger(log_file: Path) -> logging.Logger:
    ensure_dir(log_file.parent)

    logger = logging.getLogger("promote_model")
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


# =========================
# model meta / metrics
# =========================
def load_candidate_meta(candidate_output_dir: Path) -> Dict[str, Any]:
    return read_json(candidate_output_dir / "candidate_meta.json", default={})


def load_production_meta(production_dir: Path) -> Dict[str, Any]:
    return read_json(production_dir / "model_meta.json", default={})


def extract_metric(meta: Dict[str, Any], key: str) -> Optional[float]:
    extracted = meta.get("extracted_metrics", {})
    if isinstance(extracted, dict):
        return safe_float(extracted.get(key))
    metrics = meta.get("metrics", {})
    if isinstance(metrics, dict):
        return safe_float(metrics.get(key))
    return None


def get_candidate_threshold_path(candidate_meta: Dict[str, Any]) -> Optional[Path]:
    extracted = candidate_meta.get("extracted_metrics", {})
    if not isinstance(extracted, dict):
        return None

    threshold_file = extracted.get("threshold_file")
    if threshold_file:
        p = Path(str(threshold_file))
        if p.exists():
            return p
    return None


# =========================
# promotion decision
# =========================
def decide_promotion(
    candidate_macro_f1: Optional[float],
    production_macro_f1: Optional[float],
    candidate_micro_f1: Optional[float],
    production_micro_f1: Optional[float],
    min_candidate_macro_f1: float,
    max_macro_drop: float,
    allow_promote_without_production: bool,
    use_micro_as_tiebreaker: bool,
) -> tuple[bool, List[str]]:
    reasons: List[str] = []

    if production_macro_f1 is None and production_micro_f1 is None:
        if allow_promote_without_production:
            if candidate_macro_f1 is None and candidate_micro_f1 is None:
                return False, ["production 없음 + candidate metrics도 없음"]
            if candidate_macro_f1 is not None and candidate_macro_f1 < min_candidate_macro_f1:
                return False, [f"초기 승격이지만 candidate_macro_f1 {candidate_macro_f1:.4f} < 기준 {min_candidate_macro_f1:.4f}"]
            reasons.append("production 모델이 없어 최초 승격 수행")
            return True, reasons
        return False, ["production 모델 없음 + 자동 최초 승격 비허용"]

    if candidate_macro_f1 is None and candidate_micro_f1 is None:
        return False, ["candidate metrics가 없어 승격 불가"]

    if candidate_macro_f1 is not None:
        if candidate_macro_f1 < min_candidate_macro_f1:
            return False, [f"candidate_macro_f1 {candidate_macro_f1:.4f} < 최소 기준 {min_candidate_macro_f1:.4f}"]

        if production_macro_f1 is not None:
            diff = candidate_macro_f1 - production_macro_f1
            if diff >= 0:
                reasons.append(f"candidate macro_f1 개선 ({candidate_macro_f1:.4f} >= {production_macro_f1:.4f})")
                return True, reasons

            if abs(diff) <= max_macro_drop:
                if use_micro_as_tiebreaker and candidate_micro_f1 is not None and production_micro_f1 is not None:
                    if candidate_micro_f1 >= production_micro_f1:
                        reasons.append(
                            f"candidate macro_f1 소폭 하락({diff:.4f})이지만 허용 범위 내이고 micro_f1 개선/동등"
                        )
                        return True, reasons
                    return False, [
                        f"candidate macro_f1 소폭 하락({diff:.4f})은 허용 범위 내지만 micro_f1 악화"
                    ]

                reasons.append(f"candidate macro_f1 소폭 하락({diff:.4f})이지만 허용 범위 내")
                return True, reasons

            return False, [f"candidate macro_f1 하락폭 {abs(diff):.4f} > 허용치 {max_macro_drop:.4f}"]

        reasons.append("production macro_f1 정보 없음, candidate macro_f1 기준으로 승격")
        return True, reasons

    if candidate_micro_f1 is not None and production_micro_f1 is not None:
        if candidate_micro_f1 >= production_micro_f1:
            reasons.append(f"candidate micro_f1 개선 ({candidate_micro_f1:.4f} >= {production_micro_f1:.4f})")
            return True, reasons
        return False, [f"candidate micro_f1 {candidate_micro_f1:.4f} < production {production_micro_f1:.4f}"]

    return False, ["승격 판단에 필요한 metric이 충분하지 않음"]


# =========================
# archive / promote
# =========================
def archive_current_production(
    production_dir: Path,
    archive_root: Path,
    archive_tag: str,
    logger: logging.Logger,
) -> Optional[Path]:
    if not production_dir.exists():
        return None

    model_file = production_dir / "keyword_model.pth"
    threshold_file = production_dir / "thresholds.json"
    meta_file = production_dir / "model_meta.json"

    if not model_file.exists() and not threshold_file.exists() and not meta_file.exists():
        return None

    archive_dir = archive_root / archive_tag
    ensure_dir(archive_dir)

    if model_file.exists():
        move_if_exists(model_file, archive_dir / model_file.name)
    if threshold_file.exists():
        move_if_exists(threshold_file, archive_dir / threshold_file.name)
    if meta_file.exists():
        move_if_exists(meta_file, archive_dir / meta_file.name)

    logger.info("기존 production archive 완료: %s", archive_dir)
    return archive_dir


def promote_candidate_to_production(
    candidate_checkpoint_path: Path,
    candidate_threshold_path: Optional[Path],
    candidate_meta: Dict[str, Any],
    production_dir: Path,
    logger: logging.Logger,
) -> tuple[Path, Optional[Path], Path]:
    ensure_dir(production_dir)

    production_checkpoint_path = production_dir / "keyword_model.pth"
    production_threshold_path = production_dir / "thresholds.json"
    production_meta_path = production_dir / "model_meta.json"

    copy_file(candidate_checkpoint_path, production_checkpoint_path)
    logger.info("candidate checkpoint -> production 복사 완료")

    copied_threshold_path: Optional[Path] = None
    if candidate_threshold_path and candidate_threshold_path.exists():
        copy_file(candidate_threshold_path, production_threshold_path)
        copied_threshold_path = production_threshold_path
        logger.info("candidate threshold -> production 복사 완료")

    production_meta = {
        "version": candidate_meta.get("run_id"),
        "promoted_at": now_iso(),
        "run_id": candidate_meta.get("run_id"),
        "checkpoint_path": str(production_checkpoint_path),
        "threshold_path": str(copied_threshold_path) if copied_threshold_path else None,
        "source_candidate_meta": candidate_meta,
        "metrics": candidate_meta.get("extracted_metrics", {}),
        "extracted_metrics": candidate_meta.get("extracted_metrics", {}),
        "metrics_files": candidate_meta.get("metrics_files", []),
        "init_checkpoint": candidate_meta.get("init_checkpoint_used"),
    }
    write_json(production_meta_path, production_meta)
    logger.info("production model_meta.json 갱신 완료")

    return production_checkpoint_path, copied_threshold_path, production_meta_path


# =========================
# dynamic import of model3
# =========================
def load_model_module(model_script_path: Path):
    spec = importlib.util.spec_from_file_location("evenoven_model3", str(model_script_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"model script load 실패: {model_script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def generate_keyword_results(
    *,
    model_script_path: Path,
    checkpoint_path: Path,
    raw_input_path: Path,
    base_keywords_path: Path,
    new_keywords_path: Path,
    alias_keywords_path: Path,
    logger: logging.Logger,
) -> List[Dict[str, Any]]:
    if not raw_input_path.exists():
        raise FileNotFoundError(f"raw input not found: {raw_input_path}")
    if not checkpoint_path.exists():
        raise FileNotFoundError(f"checkpoint not found: {checkpoint_path}")

    model_module = load_model_module(model_script_path)

    logger.info("model3 module load 완료: %s", model_script_path)

    module_logger = model_module.setup_logger(None)
    alias_to_canonical, alias_canonical_to_category, _, _ = model_module.load_alias_keywords(
        str(alias_keywords_path), module_logger
    )

    kw_by_cat, _, _, _, _, _ = model_module.load_keyword_config(
        str(base_keywords_path),
        str(new_keywords_path),
        module_logger,
        alias_to_canonical=alias_to_canonical,
        alias_canonical_to_category=alias_canonical_to_category,
    )

    model, tokenizer, label_list_ckpt, kw2cat_ckpt = model_module.load_trained_model_for_inference(
        str(checkpoint_path),
        module_logger,
    )

    results: List[Dict[str, Any]] = []

    for item in iter_jsonl(raw_input_path):
        bakery_id = item.get("bakery_id")
        place_name = item.get("place_name")
        reviews = item.get("reviews", []) or []
        texts = [r.get("review_content", "") for r in reviews if r.get("review_content", "")]
        review_keywords = item.get("review_keywords", []) or []

        if not bakery_id:
            continue

        profile = model_module.build_place_profile_from_review_keywords(review_keywords)

        infer_result = model_module.predict_keywords_for_texts(
            texts=texts,
            model=model,
            tokenizer=tokenizer,
            label_list=label_list_ckpt,
            kw_by_cat=kw_by_cat,
            kw2cat=kw2cat_ckpt,
            place_profile=profile,
            alias_to_canonical=alias_to_canonical,
        )

        results.append(
            {
                "bakery_id": bakery_id,
                "keywords": infer_result.get("final_keywords", []),
                "keyword_details": infer_result,
            }
        )

    logger.info("keyword 결과 생성 완료 | rows=%d", len(results))
    return results


# =========================
# gcs upload
# =========================
def upload_jsonl_rows_to_gcs(
    *,
    project_id: str,
    bucket_name: str,
    task_name: str,
    rows: List[Dict[str, Any]],
    date_str: Optional[str] = None,
    logger: Optional[logging.Logger] = None,
) -> str:
    if date_str is None:
        date_str = datetime.now().strftime("%Y%m%d")

    blob_path = f"ai_results/{task_name}/dt={date_str}/results.jsonl"

    client = storage.Client(project=project_id)
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(blob_path)

    payload = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
    blob.upload_from_string(payload, content_type="application/jsonl")

    gcs_uri = f"gs://{bucket_name}/{blob_path}"
    if logger:
        logger.info("GCS 업로드 완료: %s", gcs_uri)
    return gcs_uri


# =========================
# keyword finalize
# =========================
KEYWORD_CATEGORIES = ["menu", "taste", "texture", "topping", "store"]


def merge_new_into_base(base_path: Path, new_path: Path, logger: logging.Logger) -> int:
    if not new_path.exists():
        logger.info("new_keyword 파일이 없어 merge 생략")
        return 0

    base_data = read_json(base_path, default={})
    new_data = read_json(new_path, default={})

    merged_count = 0

    for key in KEYWORD_CATEGORIES:
        base_vals = base_data.get(key, []) or []
        new_vals = new_data.get(key, []) or []
        before = len(set(base_vals))
        merged = sorted(set(base_vals + new_vals))
        after = len(set(merged))
        merged_count += max(0, after - before)
        base_data[key] = merged

    all_keywords: List[str] = []
    for key in KEYWORD_CATEGORIES:
        all_keywords.extend(base_data.get(key, []))
    base_data["all_keywords"] = sorted(set(all_keywords))

    write_json(base_path, base_data)
    logger.info("base_keywords 병합 완료 | added=%d", merged_count)
    return merged_count


# =========================
# main
# =========================
def run_promote(args: argparse.Namespace) -> PromoteSummary:
    started_at = now_iso()

    state_dir = Path(args.state_dir)
    production_dir = Path(args.production_dir)
    archive_dir = Path(args.archive_dir)
    report_dir = Path(args.report_dir)
    log_file = Path(args.log_file)

    ensure_dir(state_dir)
    ensure_dir(production_dir)
    ensure_dir(archive_dir)
    ensure_dir(report_dir)
    ensure_dir(log_file.parent)

    logger = setup_logger(log_file)
    logger.info("===== promote_model 시작 =====")

    run_id = ""
    archived_production_dir: Optional[str] = None
    candidate_threshold_path_str: Optional[str] = None
    production_threshold_path_str: Optional[str] = None
    candidate_meta_path_str: Optional[str] = None

    candidate_checkpoint_path = Path()
    production_checkpoint_path = production_dir / "keyword_model.pth"
    production_meta_path = production_dir / "model_meta.json"

    candidate_macro_f1: Optional[float] = None
    production_macro_f1: Optional[float] = None
    candidate_micro_f1: Optional[float] = None
    production_micro_f1: Optional[float] = None
    promotion_reason: List[str] = []
    promoted = False

    uploaded_keywords_result_path: Optional[str] = None
    uploaded_keywords_count = 0
    merged_new_keywords = False
    merged_new_keyword_count = 0
    new_keyword_deleted = False

    report_path = report_dir / f"promote_report_{now_str()}.json"

    try:
        last_train_state = load_last_train_state(state_dir)
        if not last_train_state:
            raise FileNotFoundError(f"last_train_state.json not found in {state_dir}")

        run_id = str(last_train_state.get("run_id", "")).strip()
        if not run_id:
            raise ValueError("last_train_state.json 에 run_id가 없습니다")

        candidate_output_dir = Path(str(last_train_state.get("candidate_output_dir", "")))
        candidate_checkpoint_path = Path(str(last_train_state.get("candidate_checkpoint_path", "")))

        if args.require_candidate_checkpoint and not candidate_checkpoint_path.exists():
            raise FileNotFoundError(f"candidate checkpoint not found: {candidate_checkpoint_path}")

        candidate_meta_path = candidate_output_dir / "candidate_meta.json"
        candidate_meta_path_str = str(candidate_meta_path) if candidate_meta_path.exists() else None
        candidate_meta = load_candidate_meta(candidate_output_dir)

        production_meta = load_production_meta(production_dir)

        candidate_macro_f1 = extract_metric(candidate_meta, "macro_f1")
        candidate_micro_f1 = extract_metric(candidate_meta, "micro_f1")
        production_macro_f1 = extract_metric(production_meta, "macro_f1")
        production_micro_f1 = extract_metric(production_meta, "micro_f1")

        candidate_threshold_path = get_candidate_threshold_path(candidate_meta)
        candidate_threshold_path_str = str(candidate_threshold_path) if candidate_threshold_path else None

        logger.info("run_id=%s", run_id)
        logger.info("candidate_macro_f1=%s", candidate_macro_f1)
        logger.info("production_macro_f1=%s", production_macro_f1)
        logger.info("candidate_micro_f1=%s", candidate_micro_f1)
        logger.info("production_micro_f1=%s", production_micro_f1)

        should_promote, promotion_reason = decide_promotion(
            candidate_macro_f1=candidate_macro_f1,
            production_macro_f1=production_macro_f1,
            candidate_micro_f1=candidate_micro_f1,
            production_micro_f1=production_micro_f1,
            min_candidate_macro_f1=args.min_candidate_macro_f1,
            max_macro_drop=args.max_macro_drop,
            allow_promote_without_production=args.allow_promote_without_production,
            use_micro_as_tiebreaker=args.use_micro_as_tiebreaker,
        )

        if should_promote:
            archive_tag = f"{run_id}_backup_before_promote"
            archived_dir_path = archive_current_production(
                production_dir=production_dir,
                archive_root=archive_dir,
                archive_tag=archive_tag,
                logger=logger,
            )
            archived_production_dir = str(archived_dir_path) if archived_dir_path else None

            production_checkpoint_path, production_threshold_path, production_meta_path = promote_candidate_to_production(
                candidate_checkpoint_path=candidate_checkpoint_path,
                candidate_threshold_path=candidate_threshold_path,
                candidate_meta=candidate_meta,
                production_dir=production_dir,
                logger=logger,
            )
            production_threshold_path_str = str(production_threshold_path) if production_threshold_path else None
            promoted = True
            logger.info("승격 완료")

            # 1) keyword 결과 생성 + 업로드
            if args.enable_keywords_results_upload:
                new_keywords_path = Path(str(last_train_state.get("new_keywords_path", args.new_keywords_path)))
                keyword_rows = generate_keyword_results(
                    model_script_path=Path(args.model_script_path),
                    checkpoint_path=production_checkpoint_path,
                    raw_input_path=Path(args.raw_input),
                    base_keywords_path=Path(args.base_keywords_path),
                    new_keywords_path=new_keywords_path,
                    alias_keywords_path=Path(args.alias_keywords_path),
                    logger=logger,
                )
                uploaded_keywords_count = len(keyword_rows)

                if keyword_rows:
                    uploaded_keywords_result_path = upload_jsonl_rows_to_gcs(
                        project_id=args.gcs_project_id,
                        bucket_name=args.gcs_bucket_name,
                        task_name="keywords",
                        rows=keyword_rows,
                        logger=logger,
                    )

            # 2) new_keyword -> base_keywords merge
            if args.merge_new_into_base_on_promote:
                new_keywords_path = Path(str(last_train_state.get("new_keywords_path", args.new_keywords_path)))
                merged_new_keyword_count = merge_new_into_base(
                    base_path=Path(args.base_keywords_path),
                    new_path=new_keywords_path,
                    logger=logger,
                )
                merged_new_keywords = merged_new_keyword_count > 0 or new_keywords_path.exists()

                if args.delete_new_keyword_on_promote and new_keywords_path.exists():
                    new_keywords_path.unlink(missing_ok=True)
                    new_keyword_deleted = True
                    logger.info("new_keyword 삭제 완료: %s", new_keywords_path)

            # 3) production meta에 업로드 결과 반영
            production_meta = read_json(production_meta_path, default={})
            production_meta["gcs_results_path"] = uploaded_keywords_result_path
            production_meta["uploaded_keywords_count"] = uploaded_keywords_count
            production_meta["merged_new_keywords"] = merged_new_keywords
            production_meta["merged_new_keyword_count"] = merged_new_keyword_count
            production_meta["new_keyword_deleted"] = new_keyword_deleted
            write_json(production_meta_path, production_meta)

        else:
            logger.info("승격 조건 미충족")
            promoted = False

        summary = PromoteSummary(
            success=True,
            promoted=promoted,
            started_at=started_at,
            finished_at=now_iso(),
            run_id=run_id,
            candidate_checkpoint_path=str(candidate_checkpoint_path),
            candidate_threshold_path=candidate_threshold_path_str,
            candidate_meta_path=candidate_meta_path_str,
            production_checkpoint_path=str(production_checkpoint_path),
            production_threshold_path=production_threshold_path_str,
            production_meta_path=str(production_meta_path),
            archived_production_dir=archived_production_dir,
            candidate_macro_f1=candidate_macro_f1,
            production_macro_f1=production_macro_f1,
            candidate_micro_f1=candidate_micro_f1,
            production_micro_f1=production_micro_f1,
            promotion_reason=promotion_reason,
            uploaded_keywords_result_path=uploaded_keywords_result_path,
            uploaded_keywords_count=uploaded_keywords_count,
            merged_new_keywords=merged_new_keywords,
            merged_new_keyword_count=merged_new_keyword_count,
            new_keyword_deleted=new_keyword_deleted,
            report_path=str(report_path),
            error=None,
        )
        write_json(report_path, asdict(summary))

        logger.info("report_path=%s", report_path)
        logger.info("===== promote_model 종료 =====")
        return summary

    except Exception as e:
        logger.exception("promote_model 실행 중 오류 발생")

        summary = PromoteSummary(
            success=False,
            promoted=False,
            started_at=started_at,
            finished_at=now_iso(),
            run_id=run_id,
            candidate_checkpoint_path=str(candidate_checkpoint_path) if str(candidate_checkpoint_path) else "",
            candidate_threshold_path=candidate_threshold_path_str,
            candidate_meta_path=candidate_meta_path_str,
            production_checkpoint_path=str(production_checkpoint_path),
            production_threshold_path=production_threshold_path_str,
            production_meta_path=str(production_meta_path),
            archived_production_dir=archived_production_dir,
            candidate_macro_f1=candidate_macro_f1,
            production_macro_f1=production_macro_f1,
            candidate_micro_f1=candidate_micro_f1,
            production_micro_f1=production_micro_f1,
            promotion_reason=promotion_reason,
            uploaded_keywords_result_path=uploaded_keywords_result_path,
            uploaded_keywords_count=uploaded_keywords_count,
            merged_new_keywords=merged_new_keywords,
            merged_new_keyword_count=merged_new_keyword_count,
            new_keyword_deleted=new_keyword_deleted,
            report_path=str(report_path),
            error=str(e),
        )
        write_json(report_path, asdict(summary))
        return summary


# =========================
# CLI
# =========================
def build_argparser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="candidate 모델 production 승격 + 업로드 + 키워드 정리")

    parser.add_argument("--state_dir", type=str, default="state")
    parser.add_argument("--production_dir", type=str, default="models/production")
    parser.add_argument("--archive_dir", type=str, default="models/archive")
    parser.add_argument("--report_dir", type=str, default="artifacts/reports/evaluation")
    parser.add_argument("--log_file", type=str, default="artifacts/logs/promote_model.log")

    parser.add_argument("--min_candidate_macro_f1", type=float, default=0.0)
    parser.add_argument("--max_macro_drop", type=float, default=0.01)
    parser.add_argument("--allow_promote_without_production", action="store_true")
    parser.add_argument("--use_micro_as_tiebreaker", action="store_true")
    parser.add_argument("--require_candidate_checkpoint", action="store_true")

    parser.add_argument("--enable_keywords_results_upload", action="store_true")
    parser.add_argument("--gcs_project_id", type=str, default="evenoven")
    parser.add_argument("--gcs_bucket_name", type=str, default="evenoven-crawler")

    parser.add_argument("--model_script_path", type=str, default="scripts/model3.py")
    parser.add_argument("--raw_input", type=str, default="data/raw/bakery_reviews_latest.jsonl")
    parser.add_argument("--base_keywords_path", type=str, default="artifacts/keywords/base_keywords.json")
    parser.add_argument("--new_keywords_path", type=str, default="artifacts/keywords/new_keyword.json")
    parser.add_argument("--alias_keywords_path", type=str, default="artifacts/keywords/alias_keywords.json")

    parser.add_argument("--merge_new_into_base_on_promote", action="store_true")
    parser.add_argument("--delete_new_keyword_on_promote", action="store_true")

    return parser


def main() -> None:
    parser = build_argparser()
    args = parser.parse_args()

    summary = run_promote(args)

    if summary.success:
        print("\n promote_model 실행 성공")
        print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
        sys.exit(0)
    else:
        print("\n promote_model 실행 실패")
        print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
        sys.exit(1)


if __name__ == "__main__":
    main()