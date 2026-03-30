# jobs/sync_reviews_from_bq.py
# -*- coding: utf-8 -*-

"""
BigQuery에서 최신 bakery review 데이터를 내려받아
로컬 raw jsonl 파일로 저장하는 스크립트.

기능:
1. 최근 N개의 batch_id 조회
2. bakery + review 데이터를 batch 기준으로 집계
3. bakery_id 기준 중복 제거
4. jsonl 저장
5. latest 파일 갱신
6. state/last_batch_state.json 저장
7. sync report 저장

실행 예:
python jobs/sync_reviews_from_bq.py ^
  --project_id evenoven ^
  --dataset evenoven_dataset ^
  --review_table bakery_review ^
  --meta_table bakery_meta_history ^
  --limit_batches 100 ^
  --output_dir data/raw ^
  --state_dir state ^
  --report_dir artifacts/reports/sync ^
  --log_file artifacts/logs/sync_reviews.log ^
  --credentials secrets/evenoven-d66f623187ed.json
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from google.cloud import bigquery
from google.oauth2 import service_account


# =========================
# state manager import
# =========================
try:
    from utils.state_manager import (
        load_last_batch_state,
        save_last_batch_state,
        get_last_batch_state_path,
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

    def get_last_batch_state_path(state_dir: str | Path | None = None) -> Path:
        return _state_base(state_dir) / "last_batch_state.json"

    def load_last_batch_state(state_dir: str | Path | None = None) -> Dict[str, Any]:
        return _read_json(get_last_batch_state_path(state_dir), default={})

    def save_last_batch_state(
        payload: Dict[str, Any],
        state_dir: str | Path | None = None,
    ) -> Path:
        path = get_last_batch_state_path(state_dir)
        _write_json(path, payload)
        return path


# =========================
# 데이터 클래스
# =========================
@dataclass
class SyncSummary:
    success: bool
    synced_at: str
    project_id: str
    dataset: str
    review_table: str
    meta_table: str
    limit_batches: int
    batch_ids: List[str]
    bakery_count: int
    output_path: str
    latest_path: str
    report_path: str
    dedup_key: str
    error: Optional[str] = None


# =========================
# 로깅
# =========================
def setup_logger(log_file: Path) -> logging.Logger:
    log_file.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("sync_reviews_from_bq")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    return logger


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


def json_default_serializer(obj):
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return str(obj)


def write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(
                json.dumps(
                    row,
                    ensure_ascii=False,
                    default=json_default_serializer,
                ) + "\n"
            )


def safe_json_loads(text: Optional[str]) -> Dict[str, Any]:
    if not text:
        return {}
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def copy_as_latest(src: Path, latest_path: Path) -> None:
    ensure_dir(latest_path.parent)
    shutil.copyfile(src, latest_path)


# =========================
# BigQuery
# =========================
def create_bq_client(project_id: str, credentials_path: Optional[str]) -> bigquery.Client:
    if credentials_path:
        credentials = service_account.Credentials.from_service_account_file(credentials_path)
        return bigquery.Client(project=project_id, credentials=credentials)
    return bigquery.Client(project=project_id)


def fetch_recent_batch_ids(
    client: bigquery.Client,
    project_id: str,
    dataset: str,
    review_table: str,
    limit_batches: int,
) -> List[str]:
    query = f"""
    SELECT DISTINCT batch_id
    FROM `{project_id}.{dataset}.{review_table}`
    ORDER BY batch_id DESC
    LIMIT {limit_batches}
    """

    df = client.query(query).to_dataframe()
    if df.empty:
        return []

    batch_ids = df["batch_id"].dropna().astype(str).tolist()
    return batch_ids


def fetch_bakery_review_rows(
    client: bigquery.Client,
    project_id: str,
    dataset: str,
    review_table: str,
    meta_table: str,
    batch_ids: List[str],
) -> List[Dict[str, Any]]:
    if not batch_ids:
        return []

    batch_condition = "', '".join(batch_ids)

    query = f"""
    SELECT
        b.id AS bakery_id,
        b.name AS place_name,
        b.raw_data,
        ARRAY_AGG(
            STRUCT(
                r.content AS review_content,
                r.score AS score_original,
                STRUCT(
                    r.visit_date AS date,
                    r.visit_day AS day,
                    r.time_of_visit AS time_of_visit,
                    r.reservation_status AS reservation_status,
                    r.waiting_time AS waiting_time,
                    r.purpose AS purpose_1,
                    r.visitor_type AS visitor_type_1
                ) AS visit_details
            )
        ) AS reviews
    FROM `{project_id}.{dataset}.{review_table}` r
    JOIN `{project_id}.{dataset}.{meta_table}` b
      ON r.bakery_id = b.id
     AND r.batch_id = b.batch_id
    WHERE r.batch_id IN ('{batch_condition}')
      AND r.content IS NOT NULL
    GROUP BY b.id, b.name, b.raw_data
    """

    rows = client.query(query).result()

    final_data: List[Dict[str, Any]] = []
    for row in rows:
        raw = safe_json_loads(row.raw_data)

        reviews = []
        for review in row.reviews:
            review_dict = dict(review)
            visit_details = review_dict.get("visit_details")
            if visit_details is not None:
                review_dict["visit_details"] = dict(visit_details)
            reviews.append(review_dict)

        data_item = {
            "bakery_id": str(row.bakery_id),
            "place_name": row.place_name,
            "review_keywords": raw.get("review_keywords", []),
            "reviews": reviews,
        }
        final_data.append(data_item)

    return final_data


# =========================
# 후처리
# =========================
def deduplicate_by_bakery_id(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not rows:
        return []

    df = pd.DataFrame(rows)
    if "bakery_id" not in df.columns:
        return rows

    df = df.drop_duplicates(subset=["bakery_id"], keep="first")
    deduped_rows = df.to_dict("records")
    return deduped_rows


# =========================
# 메인 로직
# =========================
def run_sync(args: argparse.Namespace) -> SyncSummary:
    timestamp = now_str()

    output_dir = Path(args.output_dir)
    state_dir = Path(args.state_dir)
    report_dir = Path(args.report_dir)
    log_file = Path(args.log_file)

    ensure_dir(output_dir)
    ensure_dir(state_dir)
    ensure_dir(report_dir)
    ensure_dir(log_file.parent)

    logger = setup_logger(log_file)
    logger.info("===== sync_reviews_from_bq 시작 =====")

    output_path = output_dir / f"bakery_reviews_{timestamp}.jsonl"
    latest_path = output_dir / "bakery_reviews_latest.jsonl"
    state_path = get_last_batch_state_path(state_dir)
    report_path = report_dir / f"sync_report_{timestamp}.json"

    try:
        logger.info("BigQuery client 생성 중...")
        client = create_bq_client(
            project_id=args.project_id,
            credentials_path=args.credentials,
        )

        logger.info("최근 batch_id 조회 중...")
        batch_ids = fetch_recent_batch_ids(
            client=client,
            project_id=args.project_id,
            dataset=args.dataset,
            review_table=args.review_table,
            limit_batches=args.limit_batches,
        )

        if not batch_ids:
            logger.warning("조회된 batch_id가 없습니다. 작업을 종료합니다.")

            summary = SyncSummary(
                success=False,
                synced_at=now_iso(),
                project_id=args.project_id,
                dataset=args.dataset,
                review_table=args.review_table,
                meta_table=args.meta_table,
                limit_batches=args.limit_batches,
                batch_ids=[],
                bakery_count=0,
                output_path=str(output_path),
                latest_path=str(latest_path),
                report_path=str(report_path),
                dedup_key="bakery_id",
                error="No batch_id found",
            )
            write_json(report_path, asdict(summary))
            return summary

        logger.info("대상 batch 수: %d", len(batch_ids))
        logger.info("리뷰 데이터 조회 중...")

        rows = fetch_bakery_review_rows(
            client=client,
            project_id=args.project_id,
            dataset=args.dataset,
            review_table=args.review_table,
            meta_table=args.meta_table,
            batch_ids=batch_ids,
        )

        logger.info("원본 bakery row 수: %d", len(rows))

        deduped_rows = deduplicate_by_bakery_id(rows)
        logger.info("중복 제거 후 bakery row 수: %d", len(deduped_rows))

        logger.info("jsonl 저장 중: %s", output_path)
        write_jsonl(output_path, deduped_rows)

        logger.info("latest 파일 갱신 중: %s", latest_path)
        copy_as_latest(output_path, latest_path)

        previous_state = load_last_batch_state(state_dir=state_dir)
        state_data = {
            "last_sync_at": now_iso(),
            "last_batch_ids": batch_ids,
            "last_output_path": str(output_path),
            "latest_output_path": str(latest_path),
            "bakery_count": len(deduped_rows),
            "previous_last_batch_ids": previous_state.get("last_batch_ids", []),
        }
        save_last_batch_state(state_data, state_dir=state_dir)

        summary = SyncSummary(
            success=True,
            synced_at=now_iso(),
            project_id=args.project_id,
            dataset=args.dataset,
            review_table=args.review_table,
            meta_table=args.meta_table,
            limit_batches=args.limit_batches,
            batch_ids=batch_ids,
            bakery_count=len(deduped_rows),
            output_path=str(output_path),
            latest_path=str(latest_path),
            report_path=str(report_path),
            dedup_key="bakery_id",
            error=None,
        )

        write_json(report_path, asdict(summary))

        logger.info("last_batch_state_path=%s", state_path)
        logger.info("동기화 완료")
        logger.info("output_path=%s", output_path)
        logger.info("latest_path=%s", latest_path)
        logger.info("report_path=%s", report_path)
        logger.info("===== sync_reviews_from_bq 종료 =====")

        return summary

    except Exception as e:
        logger.exception("동기화 중 오류 발생")

        summary = SyncSummary(
            success=False,
            synced_at=now_iso(),
            project_id=args.project_id,
            dataset=args.dataset,
            review_table=args.review_table,
            meta_table=args.meta_table,
            limit_batches=args.limit_batches,
            batch_ids=[],
            bakery_count=0,
            output_path=str(output_path),
            latest_path=str(latest_path),
            report_path=str(report_path),
            dedup_key="bakery_id",
            error=str(e),
        )
        write_json(report_path, asdict(summary))
        return summary


# =========================
# CLI
# =========================
def build_argparser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="BigQuery에서 bakery review 데이터를 동기화합니다."
    )
    parser.add_argument("--project_id", type=str, default="evenoven")
    parser.add_argument("--dataset", type=str, default="evenoven_dataset")
    parser.add_argument("--review_table", type=str, default="bakery_review")
    parser.add_argument("--meta_table", type=str, default="bakery_meta_history")
    parser.add_argument("--limit_batches", type=int, default=100)

    parser.add_argument("--output_dir", type=str, default="data/raw")
    parser.add_argument("--state_dir", type=str, default="state")
    parser.add_argument("--report_dir", type=str, default="artifacts/reports/sync")
    parser.add_argument("--log_file", type=str, default="artifacts/logs/sync_reviews.log")

    parser.add_argument(
        "--credentials",
        type=str,
        default=None,
        help="서비스 계정 json 경로. 지정하지 않으면 GOOGLE_APPLICATION_CREDENTIALS 사용",
    )
    return parser


def main() -> None:
    parser = build_argparser()
    args = parser.parse_args()

    summary = run_sync(args)

    if summary.success:
        print("\n sync 성공")
        print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
        sys.exit(0)
    else:
        print("\n sync 실패")
        print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
        sys.exit(1)


if __name__ == "__main__":
    main()