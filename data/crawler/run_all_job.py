from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Iterable

from .checkpoint import get_mode_cursor, load_state, next_mode_state, save_state_atomic
from .gcp_loader import GcpConfig, upload_run_outputs
from .logger import build_logger
from .runtime import AppConfig, output_dir, state_path

Task = tuple[str, str]
Plan = list[tuple[str, list[str]]]

_MODE_OUTPUT_FILE: dict[str, str] = {
    "place": "place.jsonl",
    "review": "review.jsonl",
    "post": "post.jsonl",
    "comment": "comment.jsonl",
    "search_result": "search_result.jsonl",
}

_RETRY_EMPTY_MODES = {"place", "review", "post", "comment", "search_result"}


def build_plan(include_community: bool = False, profile: str = "full") -> Plan:
    profile = str(profile or "full").strip().lower()
    if profile not in {"full", "ai_core", "review_strict", "review_fast", "naver_only"}:
        raise ValueError(f"Unsupported RUN_ALL_PROFILE={profile}. use full|ai_core|review_strict|review_fast")

    if profile == "ai_core":
        return [
            ("naver_place", ["review", "place", "search_result"]),
            ("kakao_map", ["review", "place", "search_result"]),
            ("diningcode", ["review", "place", "search_result"]),
        ]
    if profile == "review_strict":
        # Emergency profile for review quality focus only.
        return [
            ("naver_place", ["review"]),
            ("diningcode", ["review"]),
            ("kakao_map", ["review"]),
        ]
    if profile == "review_fast":
        # Fast recheck profile: only review collection from core sources.
        return [
            ("naver_place", ["review"]),
            ("kakao_map", ["review"]),
        ]
    
    if profile == "naver_only":
    # naver_place 리뷰만 수집.
        return [
            ("naver_place", ["review"]),
        ]

    plan: Plan = [
        ("naver_place", ["place", "review", "search_result"]),
        ("kakao_map", ["place", "review", "search_result"]),
        ("diningcode", ["place", "review", "menu", "search_result"]),
        ("mangoplate", ["place", "review", "menu", "search_result"]),
        ("siksin", ["place", "review", "menu", "search_result"]),
        ("catchtable", ["place", "waiting_snapshot", "search_result"]),
        ("tabling", ["place", "waiting_snapshot", "search_result"]),
        ("baemin", ["place", "review", "menu", "search_result"]),
        ("yogiyo", ["place", "review", "menu", "search_result"]),
        ("coupang_eats", ["place", "review", "menu", "search_result"]),
        ("naver_cafe", ["post", "comment", "search_result"]),
        ("instagram", ["post", "video", "search_result"]),
        ("x", ["post", "video", "trend_series", "search_result"]),
        ("tiktok", ["video", "trend_series", "search_result"]),
    ]

    if include_community:
        plan.extend(
            [
                ("dcinside", ["post"]),
                ("clien", ["post", "comment", "search_result"]),
                ("ruliweb", ["post", "comment", "search_result"]),
            ]
        )

    return plan


def flatten_tasks(plan: Plan, sequential: bool = False) -> list[Task]:
    tasks: list[Task] = []
    if sequential:
        for source, modes in plan:
            for mode in modes:
                tasks.append((source, mode))
        return tasks

    max_modes = max((len(modes) for _, modes in plan), default=0)
    for mode_idx in range(max_modes):
        for source, modes in plan:
            if mode_idx < len(modes):
                tasks.append((source, modes[mode_idx]))
    return tasks


def plan_key(part: int, sequential: bool, include_community: bool, tasks: Iterable[Task]) -> str:
    task_str = ",".join(f"{source}:{mode}" for source, mode in tasks)
    return (
        f"part={part}|"
        f"sequential={bool(sequential)}|"
        f"include_community={bool(include_community)}|"
        f"tasks={task_str}"
    )


def checkpoint_path(data_root: str, part: int) -> str:
    return os.path.join(data_root, "state", f"run_all_part{part}.json")


def resolve_start_index(checkpoint: dict[str, Any], key: str, total: int, no_resume: bool) -> int:
    if no_resume or not checkpoint:
        return 0

    saved_key = str(checkpoint.get("plan_key") or "")
    if saved_key != key:
        return 0

    try:
        next_task = int(checkpoint.get("next_task_index", 0))
    except Exception:
        return 0

    if 0 <= next_task < total:
        return next_task
    return 0


def _output_file_path(data_root: str, source: str, part: int, dt: str, mode: str) -> Path | None:
    filename = _MODE_OUTPUT_FILE.get(mode)
    if not filename:
        return None
    return Path(output_dir(data_root, source, part, dt)) / filename


def _jsonl_has_rows(path: Path) -> bool:
    if not path.exists() or not path.is_file():
        return False
    try:
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    return True
    except Exception:
        return False
    return False


def _reset_source_state(data_root: str, source: str, part: int, logger: Any) -> None:
    path = state_path(data_root, source, part)
    if os.path.exists(path):
        os.remove(path)
        logger.info("[RUN-ALL] source checkpoint reset source=%s path=%s", source, path)


def _reset_mode_cursor(data_root: str, source: str, part: int, mode: str, cursor: int, *, clear_block_meta: bool) -> None:
    path = state_path(data_root, source, part)
    state = load_state(path)
    merged: dict[str, Any] = dict(state) if isinstance(state, dict) else {}
    merged.update(next_mode_state(state, mode, cursor))
    if clear_block_meta:
        merged.pop("naver_blocked_until_epoch", None)
        merged.pop("naver_block_strikes", None)
    save_state_atomic(path, merged)


def _save_checkpoint(
    path: str,
    part: int,
    total: int,
    next_task_index: int,
    key: str,
    status: str,
    last_source: str,
    last_mode: str,
    message: str,
    sequential: bool,
    include_community: bool,
    profile: str,
    upload: bool,
    max_items: int | None,
) -> None:
    payload: dict[str, Any] = {
        "part": part,
        "total_tasks": total,
        "next_task_index": next_task_index,
        "plan_key": key,
        "status": status,
        "last_source": last_source,
        "last_mode": last_mode,
        "message": message,
        "options": {
            "sequential": bool(sequential),
            "include_community": bool(include_community),
            "profile": str(profile),
            "upload": bool(upload),
            "max_items": max_items,
        },
    }
    save_state_atomic(path, payload)


def run_all_job(
    *,
    part: int,
    max_items: int | None,
    headful: bool,
    sleep_base_ms: int,
    naver_sleep_base_ms: int,
    data_root: str,
    dt: str,
    include_community: bool,
    profile: str,
    sequential: bool,
    continue_on_error: bool,
    no_resume: bool,
    reset_checkpoint: bool,
    force_source_restart: bool,
    retry_empty_output: bool,
    gcp_config: GcpConfig,
    logger: Any,
    load_source_module: Callable[[str], Any],
) -> None:
    cp_path = checkpoint_path(data_root, part)
    if reset_checkpoint and os.path.exists(cp_path):
        os.remove(cp_path)
        logger.info("[RUN-ALL] checkpoint reset path=%s", cp_path)

    plan = build_plan(include_community=include_community, profile=profile)
    tasks = flatten_tasks(plan, sequential=sequential)
    total = len(tasks)
    key = plan_key(part, sequential, include_community, tasks) + f"|profile={profile}"

    if force_source_restart:
        for source in {s for s, _ in tasks}:
            _reset_source_state(data_root=data_root, source=source, part=part, logger=logger)
        no_resume = True
        logger.info("[RUN-ALL] force_source_restart enabled -> start from first task")

    checkpoint = load_state(cp_path)
    start_index = resolve_start_index(checkpoint, key, total, no_resume)
    if start_index > 0:
        logger.info("[RUN-ALL] resume next_task_index=%s total=%s", start_index, total)

    for task_index in range(start_index, total):
        source, mode = tasks[task_index]
        source_sleep = naver_sleep_base_ms if source == "naver_place" else sleep_base_ms

        source_logger = build_logger(source=source, part=part, dt=dt, data_root=data_root)
        source_logger.info(
            "start source=%s part=%s mode=%s max_items=%s headful=%s",
            source,
            part,
            mode,
            max_items,
            headful,
        )

        logger.info(
            "[RUN-ALL] (%s/%s) source=%s mode=%s part=%s max_items=%s sleep_ms=%s upload=%s",
            task_index + 1,
            total,
            source,
            mode,
            part,
            max_items,
            source_sleep,
            gcp_config.enabled,
        )

        cfg = AppConfig(
            source=source,
            part=part,
            mode=mode,
            max_items=max_items,
            headful=headful,
            sleep_base_ms=source_sleep,
            data_root=data_root,
            dt=dt,
        )

        source_state_before = load_state(state_path(data_root, source, part))
        task_start_cursor = get_mode_cursor(source_state_before, mode)

        def _run_task_once() -> None:
            source_module = load_source_module(source)
            source_module.run(part=part, mode=mode, config=cfg, logger=source_logger)

            if gcp_config.enabled:
                uploaded = upload_run_outputs(
                    config=gcp_config,
                    source=source,
                    part=part,
                    dt=dt,
                    data_root=data_root,
                    logger=source_logger,
                )
                source_logger.info("gcp upload complete files=%s", len(uploaded))

        try:
            _run_task_once()

            if retry_empty_output and mode in _RETRY_EMPTY_MODES:
                out_path = _output_file_path(data_root=data_root, source=source, part=part, dt=dt, mode=mode)
                if out_path is not None and not _jsonl_has_rows(out_path):
                    logger.warning(
                        "[RUN-ALL] empty output detected source=%s mode=%s path=%s -> retry once from cursor=%s",
                        source,
                        mode,
                        out_path,
                        task_start_cursor,
                    )
                    _reset_mode_cursor(
                        data_root=data_root,
                        source=source,
                        part=part,
                        mode=mode,
                        cursor=task_start_cursor,
                        clear_block_meta=True,
                    )
                    if out_path.exists():
                        out_path.unlink()
                    _run_task_once()

                    if not _jsonl_has_rows(out_path):
                        logger.warning(
                            "[RUN-ALL] output still empty after retry source=%s mode=%s path=%s",
                            source,
                            mode,
                            out_path,
                        )

            _save_checkpoint(
                path=cp_path,
                part=part,
                total=total,
                next_task_index=task_index + 1,
                key=key,
                status="running",
                last_source=source,
                last_mode=mode,
                message="ok",
                sequential=sequential,
                include_community=include_community,
                profile=profile,
                upload=gcp_config.enabled,
                max_items=max_items,
            )

        except Exception as exc:
            if continue_on_error:
                logger.warning("[RUN-ALL] failed source=%s mode=%s err=%s (continue)", source, mode, exc)
                _save_checkpoint(
                    path=cp_path,
                    part=part,
                    total=total,
                    next_task_index=task_index + 1,
                    key=key,
                    status="running",
                    last_source=source,
                    last_mode=mode,
                    message=f"skipped: {exc}",
                    sequential=sequential,
                    include_community=include_community,
                    profile=profile,
                    upload=gcp_config.enabled,
                    max_items=max_items,
                )
                continue

            _save_checkpoint(
                path=cp_path,
                part=part,
                total=total,
                next_task_index=task_index,
                key=key,
                status="failed",
                last_source=source,
                last_mode=mode,
                message=str(exc),
                sequential=sequential,
                include_community=include_community,
                profile=profile,
                upload=gcp_config.enabled,
                max_items=max_items,
            )
            raise

    if os.path.exists(cp_path):
        os.remove(cp_path)
    logger.info("[RUN-ALL] done")
