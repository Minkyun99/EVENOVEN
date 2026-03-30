"""
구조:
  Cloud Scheduler (매일 새벽 2시, 1개)
      → Cloud Run Job (1개)
      → main.py
      → JOB 환경변수로 실행 모드 결정
          - JOB=run_all (기본값): 크롤링 파이프라인
          - JOB=seed_update: 시드 갱신

[run_all 모드]
  오늘 요일 확인 → 일요일이면 종료, 아니면 해당 PART 실행
  → Prefect Flow
      ├ 1. 수집 (Track A)
      ├ 2. 가공 (transform)  ← 껍데기 (코드 받으면 채울 것)
      └ 3. 적재 (load)       ← 껍데기 (코드 받으면 채울 것)

[seed_update 모드]
  Public Data API로 seed_places.jsonl 갱신
  Track B 코드 나오기 전까지 임시로 사용

요일별 PART 매핑:
  월(0) → PART 0 (서울)
  화(1) → PART 1 (경기/인천)
  수(2) → PART 2 (부산/울산/경남)
  목(3) → PART 3 (대구/경북)
  금(4) → PART 4 (광주/전라/제주)
  토(5) → PART 5 (대전/세종/충청/강원)
  일(6) → 휴무 (종료)
"""

from __future__ import annotations

import importlib
import os
import sys
from datetime import datetime

from prefect import flow, task, get_run_logger

# ── 수집 (기존 크롤러 코드 그대로 import) ──────────────────────────
from crawler.gcp_loader import GcpConfig, upload_run_outputs
from crawler.runtime import AppConfig, ensure_dirs
from crawler.run_all_job import run_all_job
from crawler.logger import build_logger as crawl_logger
from crawler.seed_updater import PublicSeedUpdateConfig, update_seed_from_public_data


# ──────────────────────────────────────────────────────────────────
# 요일 → PART 매핑
# ──────────────────────────────────────────────────────────────────
WEEKDAY_TO_PART = {
    0: 0,     # 월요일 → PART 0 (서울)
    1: 1,     # 화요일 → PART 1 (경기/인천)
    2: 2,     # 수요일 → PART 2 (부산/울산/경남)
    3: 3,     # 목요일 → PART 3 (대구/경북)
    4: 4,     # 금요일 → PART 4 (광주/전라/제주)
    5: 5,     # 토요일 → PART 5 (대전/세종/충청/강원)
    6: None,  # 일요일 → 휴무
}

PART_REGION = {
    0: "서울",
    1: "경기/인천",
    2: "부산/울산/경남",
    3: "대구/경북",
    4: "광주/전라/제주",
    5: "대전/세종/충청/강원",
}


# ──────────────────────────────────────────────────────────────────
# helpers
# ──────────────────────────────────────────────────────────────────
AVAILABLE_SOURCES = {
    "naver_place", "kakao_map", "diningcode", "mangoplate", "siksin",
    "catchtable", "tabling", "baemin", "yogiyo", "coupang_eats",
    "naver_cafe", "dcinside", "clien", "ruliweb", "instagram", "x", "tiktok",
}

def _env_int(name: str, default: int | None = None) -> int | None:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return int(raw)

def _load_source_module(source: str):
    if source not in AVAILABLE_SOURCES:
        supported = ", ".join(sorted(AVAILABLE_SOURCES))
        raise ValueError(f"Unsupported SOURCE={source}. supported=[{supported}]")
    return importlib.import_module(f"crawler.sources.{source}")

def resolve_part() -> int | None:
    """
    오늘 요일을 확인해서 실행할 PART를 반환.
    환경변수 PART가 명시적으로 설정된 경우 그것을 우선 사용 (수동 실행 / 테스트용).
    일요일이면 None 반환.
    """
    env_part = os.getenv("PART", "").strip()
    if env_part != "":
        return int(env_part)

    weekday = datetime.now().weekday()  # 0=월, 1=화, ..., 6=일
    return WEEKDAY_TO_PART.get(weekday)


# ──────────────────────────────────────────────────────────────────
# seed_update 모드 (Track B 나오기 전까지 임시 사용)
# ──────────────────────────────────────────────────────────────────
def _run_seed_update(data_root: str, dt: str, part: int) -> None:
    logger = crawl_logger(source="seed_update", part=part, dt=dt, data_root=data_root)
    config = PublicSeedUpdateConfig.from_env(data_root=data_root, part=part)

    logger.info(
        "start seed_update endpoint=%s part_filter=%s page_size=%s max_pages=%s",
        config.endpoint,
        part,
        config.page_size,
        config.max_pages,
    )

    result = update_seed_from_public_data(config=config, logger=logger)
    logger.info(
        "seed_update done fetched_rows=%s written_rows=%s output=%s backup=%s",
        result.get("fetched_rows"),
        result.get("written_rows"),
        result.get("output_path"),
        result.get("backup_path"),
    )


# ──────────────────────────────────────────────────────────────────
# Task 1. 수집
# ──────────────────────────────────────────────────────────────────
@task(name="crawl", retries=2, retry_delay_seconds=60)
def crawl_task(part: int, data_root: str, dt: str, gcp_config: GcpConfig) -> None:
    logger = crawl_logger(source="run_all", part=part, dt=dt, data_root=data_root)
    ensure_dirs(data_root)

    run_all_job(
        part=part,
        max_items=_env_int("MAX_ITEMS", None),
        headful=os.getenv("HEADFUL", "0") == "1",
        sleep_base_ms=int(os.getenv("SLEEP_BASE_MS", "1200")),
        naver_sleep_base_ms=int(os.getenv("NAVER_SLEEP_BASE_MS", "1200")),
        data_root=data_root,
        dt=dt,
        include_community=(os.getenv("RUN_ALL_INCLUDE_COMMUNITY", "0") == "1"),
        sequential=(os.getenv("RUN_ALL_SEQUENTIAL", "0") == "1"),
        continue_on_error=(os.getenv("RUN_ALL_CONTINUE_ON_ERROR", "0") == "1"),
        no_resume=(os.getenv("RUN_ALL_NO_RESUME", "0") == "1"),
        reset_checkpoint=(os.getenv("RUN_ALL_RESET_CHECKPOINT", "0") == "1"),
        profile=os.getenv("RUN_ALL_PROFILE", "full"),
        force_source_restart=(os.getenv("RUN_ALL_FORCE_SOURCE_RESTART", "0") == "1"),
        retry_empty_output=(os.getenv("RUN_ALL_RETRY_EMPTY_OUTPUT", "0") == "1"),
        gcp_config=gcp_config,
        logger=logger,
        load_source_module=_load_source_module,
    )


# ──────────────────────────────────────────────────────────────────
# Task 2. 가공  ← 껍데기 (가공 코드 받으면 여기 채울 것)
# ──────────────────────────────────────────────────────────────────
@task(name="transform", retries=1, retry_delay_seconds=30)
def transform_task(part: int, dt: str) -> None:
    logger = get_run_logger()
    logger.info("transform 시작 part=%s dt=%s", part, dt)

    import sys
    sys.path.insert(0, "/app")
    sys.path.insert(0, "/app/transform")
    sys.path.insert(0, "/app/load")
    from transform.main import run_pipeline
    run_pipeline(dt=dt, parts=[part])

    logger.info("transform 완료 part=%s dt=%s", part, dt)


# ──────────────────────────────────────────────────────────────────
# Task 3. 적재  ← 껍데기 (적재 코드 받으면 여기 채울 것)
# ──────────────────────────────────────────────────────────────────
# @task(name="load", retries=1, retry_delay_seconds=30)
# def load_task(part: int, dt: str) -> None:
#     logger = get_run_logger()
#     logger.info("load 시작 part=%s dt=%s", part, dt)

#     # TODO: 적재 코드 받으면 여기에 추가
#     # from load.main import run_load
#     # run_load(part=part, dt=dt)

#     logger.info("load 완료 (현재 껍데기)")


# ──────────────────────────────────────────────────────────────────
# Flow: 수집 → 가공 → 적재 순서대로 실행
# ──────────────────────────────────────────────────────────────────
@flow(name="bakery-pipeline")
def bakery_pipeline(part: int) -> None:
    logger = get_run_logger()

    data_root = os.getenv("DATA_ROOT", "/app/data")
    dt = datetime.now().strftime("%Y%m%d")
    gcp_config = GcpConfig.from_env()

    region = PART_REGION.get(part, "알 수 없음")
    logger.info("파이프라인 시작 part=%s region=%s dt=%s", part, region, dt)

    # 1. 수집
    crawl_task(part=part, data_root=data_root, dt=dt, gcp_config=gcp_config)

    # 2. 가공
    transform_task(part=part, dt=dt)

    # 3. 적재
    # load_task(part=part, dt=dt)

    logger.info("파이프라인 완료 part=%s region=%s dt=%s", part, region, dt)


# ──────────────────────────────────────────────────────────────────
# 진입점
# ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    job = os.getenv("JOB", "run_all").strip().lower()
    data_root = os.getenv("DATA_ROOT", "/app/data")
    dt = datetime.now().strftime("%Y%m%d")

    ensure_dirs(data_root)

    # ── seed_update 모드 ──────────────────────────────────────────
    if job == "seed_update":
        part = int(os.getenv("PART", "-1"))
        if part not in {-1, 0, 1, 2, 3, 4, 5}:
            raise ValueError("PART must be -1 or between 0 and 5 for seed_update")
        print(f"seed_update 시작 part={part}")
        _run_seed_update(data_root=data_root, dt=dt, part=part)
        sys.exit(0)

    # ── run_all 모드 (기본값) ─────────────────────────────────────
    part = resolve_part()

    if part is None:
        print("오늘은 일요일 — 휴무. 파이프라인을 실행하지 않습니다.")
        sys.exit(0)

    region = PART_REGION.get(part, "알 수 없음")
    print(f"오늘 실행할 PART: {part} ({region})")

    bakery_pipeline(part=part)