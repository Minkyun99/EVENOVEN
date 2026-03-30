# jobs/05_run_keyword_inference_and_upload.py
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import os
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    from google.cloud import storage
except Exception as e:
    raise RuntimeError(
        "google-cloud-storage 패키지가 필요합니다. pip install google-cloud-storage"
    ) from e


@dataclass
class InferenceUploadSummary:
    success: bool
    started_at: str
    finished_at: str
    run_id: str

    project_id: str
    bucket_name: str
    task_name: str
    gcs_uri: Optional[str]

    raw_input_path: str
    checkpoint_path: str
    base_keywords_path: str
    new_keywords_path: str
    alias_keywords_path: str
    model_script_path: str

    output_local_jsonl_path: Optional[str]
    uploaded_rows: int
    skipped_rows: int

    report_path: str
    error: Optional[str] = None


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


def iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"JSONL 파싱 실패: line={line_no}, path={path}, error={e}") from e


def write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def append_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    ensure_dir(path.parent)
    with path.open("a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def format_seconds(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    if h > 0:
        return f"{h}h {m}m {s}s"
    if m > 0:
        return f"{m}m {s}s"
    return f"{s}s"


def setup_logger(log_file: Path) -> logging.Logger:
    ensure_dir(log_file.parent)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    logger = logging.getLogger("run_keyword_inference_and_upload")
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


def load_model_module(model_script_path: Path):
    spec = importlib.util.spec_from_file_location("evenoven_model3_infer", str(model_script_path))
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
    partial_output_path: Path,
    progress_every: int = 25,
    flush_every: int = 100,
) -> Tuple[List[Dict[str, Any]], int]:
    if not raw_input_path.exists():
        raise FileNotFoundError(f"raw input not found: {raw_input_path}")
    if not checkpoint_path.exists():
        raise FileNotFoundError(f"checkpoint not found: {checkpoint_path}")
    if not base_keywords_path.exists():
        raise FileNotFoundError(f"base keywords not found: {base_keywords_path}")
    if not alias_keywords_path.exists():
        raise FileNotFoundError(f"alias keywords not found: {alias_keywords_path}")
    if not model_script_path.exists():
        raise FileNotFoundError(f"model script not found: {model_script_path}")

    logger.info("model module 로드 시작")
    model_module = load_model_module(model_script_path)
    logger.info("model3 module load 완료: %s", model_script_path)

    module_logger = model_module.setup_logger(None)

    logger.info("alias_keywords 로드 시작")
    alias_to_canonical, alias_canonical_to_category, _, _ = model_module.load_alias_keywords(
        str(alias_keywords_path),
        module_logger,
    )

    if not new_keywords_path.exists():
        logger.warning("new_keywords_path가 없어 빈 파일로 간주합니다: %s", new_keywords_path)
        ensure_dir(new_keywords_path.parent)
        write_json(
            new_keywords_path,
            {"menu": [], "taste": [], "texture": [], "topping": [], "store": [], "all_keywords": []},
        )

    logger.info("키워드 설정 로드 시작")
    kw_by_cat, _, _, _, _, _ = model_module.load_keyword_config(
        str(base_keywords_path),
        str(new_keywords_path),
        module_logger,
        alias_to_canonical=alias_to_canonical,
        alias_canonical_to_category=alias_canonical_to_category,
    )

    logger.info("학습된 체크포인트 로드 시작")
    model, tokenizer, label_list_ckpt, kw2cat_ckpt = model_module.load_trained_model_for_inference(
        str(checkpoint_path),
        module_logger,
    )
    logger.info("학습된 체크포인트 로드 완료")

    logger.info("raw jsonl 메모리 로드 시작: %s", raw_input_path)
    all_items = list(iter_jsonl(raw_input_path))
    total_items = len(all_items)
    logger.info("추론 대상 bakery 수: %d", total_items)

    if partial_output_path.exists():
        partial_output_path.unlink()
        logger.info("기존 partial output 제거: %s", partial_output_path)

    results: List[Dict[str, Any]] = []
    buffer_rows: List[Dict[str, Any]] = []
    skipped_rows = 0
    started_at = time.time()
    last_progress_at = started_at

    for idx, item in enumerate(all_items, start=1):
        bakery_id = item.get("bakery_id")
        try:
            if not bakery_id:
                skipped_rows += 1
                logger.warning("bakery_id가 없어 row skip: index=%d", idx)
                continue

            reviews = item.get("reviews", []) or []
            texts = [
                r.get("review_content", "")
                for r in reviews
                if isinstance(r, dict) and r.get("review_content", "")
            ]
            review_keywords = item.get("review_keywords", []) or []

            if idx <= 5:
                logger.info(
                    "초기 추론 샘플 | idx=%d/%d | bakery_id=%s | review_count=%d | review_keywords=%d",
                    idx,
                    total_items,
                    bakery_id,
                    len(texts),
                    len(review_keywords),
                )

            profile = model_module.build_place_profile_from_review_keywords(review_keywords)

            infer_started = time.time()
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
            infer_elapsed = time.time() - infer_started

            row = {
                "bakery_id": bakery_id,
                "keywords": infer_result.get("final_keywords", []),
                "keyword_details": infer_result,
            }

            results.append(row)
            buffer_rows.append(row)

            if idx <= 5:
                logger.info(
                    "초기 추론 완료 | idx=%d/%d | bakery_id=%s | keyword_count=%d | item_elapsed=%.2fs",
                    idx,
                    total_items,
                    bakery_id,
                    len(row["keywords"]),
                    infer_elapsed,
                )

            if len(buffer_rows) >= flush_every:
                append_jsonl(partial_output_path, buffer_rows)
                logger.info(
                    "중간 저장 완료 | flushed=%d | partial_output=%s",
                    len(buffer_rows),
                    partial_output_path,
                )
                buffer_rows.clear()

            should_log = (
                idx <= 5
                or idx % progress_every == 0
                or idx == total_items
                or (time.time() - last_progress_at) >= 60
            )

            if should_log:
                elapsed = time.time() - started_at
                speed = idx / elapsed if elapsed > 0 else 0.0
                remaining = total_items - idx
                eta_sec = remaining / speed if speed > 0 else 0.0

                logger.info(
                    "추론 진행률: %d/%d (%.1f%%) | output=%d | skipped=%d | elapsed=%s | speed=%.2f items/s | ETA=%s",
                    idx,
                    total_items,
                    (idx / total_items * 100) if total_items > 0 else 0.0,
                    len(results),
                    skipped_rows,
                    format_seconds(elapsed),
                    speed,
                    format_seconds(eta_sec),
                )
                last_progress_at = time.time()

        except Exception as e:
            skipped_rows += 1
            logger.exception(
                "개별 bakery 추론 실패 | idx=%d/%d | bakery_id=%s | error=%s",
                idx,
                total_items,
                bakery_id,
                e,
            )

    if buffer_rows:
        append_jsonl(partial_output_path, buffer_rows)
        logger.info(
            "마지막 중간 저장 완료 | flushed=%d | partial_output=%s",
            len(buffer_rows),
            partial_output_path,
        )
        buffer_rows.clear()

    logger.info("keyword 결과 생성 완료 | rows=%d | skipped=%d", len(results), skipped_rows)
    return results, skipped_rows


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
    if logger:
        logger.info("GCS 업로드 시작 | rows=%d | bucket=%s | blob=%s", len(rows), bucket_name, blob_path)

    blob.upload_from_string(payload, content_type="application/jsonl")

    gcs_uri = f"gs://{bucket_name}/{blob_path}"
    if logger:
        logger.info("GCS 업로드 완료: %s", gcs_uri)
    return gcs_uri


def run_job(args: argparse.Namespace) -> InferenceUploadSummary:
    started_at = now_iso()
    run_id = now_str()

    checkpoint_path = Path(args.checkpoint_path)
    raw_input_path = Path(args.raw_input)
    base_keywords_path = Path(args.base_keywords_path)
    new_keywords_path = Path(args.new_keywords_path)
    alias_keywords_path = Path(args.alias_keywords_path)
    model_script_path = Path(args.model_script_path)
    report_dir = Path(args.report_dir)
    log_file = Path(args.log_file)
    local_output_dir = Path(args.local_output_dir)

    ensure_dir(report_dir)
    ensure_dir(local_output_dir)
    ensure_dir(log_file.parent)

    logger = setup_logger(log_file)
    logger.info("===== run_keyword_inference_and_upload 시작 =====")
    logger.info("run_id=%s", run_id)
    logger.info("checkpoint_path=%s", checkpoint_path)
    logger.info("raw_input_path=%s", raw_input_path)

    report_path = report_dir / f"keyword_inference_upload_report_{run_id}.json"
    local_output_path = local_output_dir / f"keywords_results_{run_id}.jsonl"
    partial_output_path = local_output_dir / f"keywords_results_{run_id}.partial.jsonl"

    if args.credentials:
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = args.credentials
        logger.info("GOOGLE_APPLICATION_CREDENTIALS 설정 완료: %s", args.credentials)
    elif not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
        logger.warning("GOOGLE_APPLICATION_CREDENTIALS 미설정 상태입니다. 기본 인증 체인을 사용합니다.")

    try:
        rows, skipped_rows = generate_keyword_results(
            model_script_path=model_script_path,
            checkpoint_path=checkpoint_path,
            raw_input_path=raw_input_path,
            base_keywords_path=base_keywords_path,
            new_keywords_path=new_keywords_path,
            alias_keywords_path=alias_keywords_path,
            logger=logger,
            partial_output_path=partial_output_path,
            progress_every=args.progress_every,
            flush_every=args.flush_every,
        )

        write_jsonl(local_output_path, rows)
        logger.info("로컬 JSONL 저장 완료: %s", local_output_path)

        gcs_uri = upload_jsonl_rows_to_gcs(
            project_id=args.project_id,
            bucket_name=args.bucket_name,
            task_name=args.task_name,
            rows=rows,
            date_str=args.date_str,
            logger=logger,
        )

        summary = InferenceUploadSummary(
            success=True,
            started_at=started_at,
            finished_at=now_iso(),
            run_id=run_id,
            project_id=args.project_id,
            bucket_name=args.bucket_name,
            task_name=args.task_name,
            gcs_uri=gcs_uri,
            raw_input_path=str(raw_input_path),
            checkpoint_path=str(checkpoint_path),
            base_keywords_path=str(base_keywords_path),
            new_keywords_path=str(new_keywords_path),
            alias_keywords_path=str(alias_keywords_path),
            model_script_path=str(model_script_path),
            output_local_jsonl_path=str(local_output_path),
            uploaded_rows=len(rows),
            skipped_rows=skipped_rows,
            report_path=str(report_path),
            error=None,
        )
        write_json(report_path, asdict(summary))
        logger.info("===== run_keyword_inference_and_upload 종료 =====")
        return summary

    except Exception as e:
        logger.exception("run_keyword_inference_and_upload 실행 중 오류 발생")
        summary = InferenceUploadSummary(
            success=False,
            started_at=started_at,
            finished_at=now_iso(),
            run_id=run_id,
            project_id=args.project_id,
            bucket_name=args.bucket_name,
            task_name=args.task_name,
            gcs_uri=None,
            raw_input_path=str(raw_input_path),
            checkpoint_path=str(checkpoint_path),
            base_keywords_path=str(base_keywords_path),
            new_keywords_path=str(new_keywords_path),
            alias_keywords_path=str(alias_keywords_path),
            model_script_path=str(model_script_path),
            output_local_jsonl_path=str(local_output_path) if local_output_path.exists() else None,
            uploaded_rows=0,
            skipped_rows=0,
            report_path=str(report_path),
            error=str(e),
        )
        write_json(report_path, asdict(summary))
        return summary


def build_argparser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="production 모델 기준 keyword 추론 후 GCS 업로드")

    parser.add_argument("--project_id", type=str, default="evenoven")
    parser.add_argument("--bucket_name", type=str, default="evenoven-crawler")
    parser.add_argument("--task_name", type=str, default="keywords")
    parser.add_argument("--date_str", type=str, default=None)
    parser.add_argument("--credentials", type=str, default="")

    parser.add_argument("--checkpoint_path", type=str, required=True)
    parser.add_argument("--raw_input", type=str, required=True)
    parser.add_argument("--base_keywords_path", type=str, required=True)
    parser.add_argument("--new_keywords_path", type=str, required=True)
    parser.add_argument("--alias_keywords_path", type=str, required=True)
    parser.add_argument("--model_script_path", type=str, required=True)

    parser.add_argument("--report_dir", type=str, default="artifacts/reports/inference")
    parser.add_argument("--log_file", type=str, default="artifacts/logs/run_keyword_inference_and_upload.log")
    parser.add_argument("--local_output_dir", type=str, default="artifacts/outputs/keywords")

    parser.add_argument("--progress_every", type=int, default=25, help="몇 건마다 진행률 로그를 찍을지")
    parser.add_argument("--flush_every", type=int, default=100, help="몇 건마다 partial jsonl에 중간 저장할지")

    return parser


if __name__ == "__main__":
    parser = build_argparser()
    args = parser.parse_args()
    summary = run_job(args)

    if summary.success:
        print("\nrun_keyword_inference_and_upload 성공")
        print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
        sys.exit(0)

    print("\nrun_keyword_inference_and_upload 실패")
    print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
    sys.exit(1)