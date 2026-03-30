from __future__ import annotations

import os
import re
from typing import Any, Dict, List
from urllib.parse import urljoin

from ..checkpoint import get_mode_cursor, load_state, next_mode_state, save_state_atomic
from ..rate_limiter import RateLimiter
from ..retry import retry
from ..runtime import (
    AppConfig,
    filter_seeds_for_part,
    load_seed_jsonl,
    output_dir,
    stable_hash,
    state_path,
    utc_now_iso,
)
from ..writer import JsonlWriter

BASE = "https://gall.dcinside.com"
BOARD_ID = "food"


def _get(url: str, timeout: int = 20) -> str:
    def _call() -> str:
        import requests

        resp = requests.get(
            url,
            timeout=timeout,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
            },
        )
        resp.raise_for_status()
        return resp.text

    return retry(_call, attempts=3)


def _resolve_post_url(href: str, no: str) -> str | None:
    href = (href or "").strip()
    if href and not href.lower().startswith("javascript:"):
        return urljoin(BASE, href)
    if re.fullmatch(r"\d+", str(no)):
        return f"{BASE}/board/view/?id={BOARD_ID}&no={no}"
    return None


def _collect_board_posts(max_pages: int = 2) -> List[Dict[str, str]]:
    from bs4 import BeautifulSoup

    rows: List[Dict[str, str]] = []
    for page_no in range(1, max_pages + 1):
        html = _get(f"{BASE}/board/lists/?id={BOARD_ID}&page={page_no}")
        soup = BeautifulSoup(html, "html.parser")
        for tr in soup.select("tr.ub-content"):
            a = tr.select_one("td.gall_tit a")
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            href = a.get("href") or ""
            no = tr.get("data-no") or stable_hash(f"{BOARD_ID}|{title}")[:12]
            url = _resolve_post_url(href, str(no))
            if not url:
                continue
            rows.append({"title": title, "url": url, "no": str(no)})
    return rows


def _parse_post_and_comments(url: str) -> tuple[str, List[str]]:
    from bs4 import BeautifulSoup

    html = _get(url)
    soup = BeautifulSoup(html, "html.parser")
    content = ""
    content_node = soup.select_one("div.writing_view_box")
    if content_node:
        content = content_node.get_text(" ", strip=True)

    comments: List[str] = []
    for c in soup.select("ul.cmt_list li.ub-content p.usertxt"):
        txt = c.get_text(" ", strip=True)
        if txt:
            comments.append(txt)
    return content, comments


def _match_seed(title: str, body: str, seeds: List[Dict[str, Any]]) -> Dict[str, Any] | None:
    blob = f"{title} {body}".lower()
    for seed in seeds:
        name = str(seed.get("name") or "").strip().lower()
        if len(name) < 2:
            continue
        if name in blob:
            return seed
    return None


def run(part: int, mode: str, config: AppConfig, logger) -> None:
    if mode != "post":
        raise ValueError("dcinside source supports MODE=post only")

    seed_path = os.path.join(config.data_root, "seed", "seed_places.jsonl")
    seeds = load_seed_jsonl(seed_path)
    part_seeds = filter_seeds_for_part(seeds, part)

    out_dir = output_dir(config.data_root, config.source, part, config.dt)
    os.makedirs(out_dir, exist_ok=True)

    state_file = state_path(config.data_root, config.source, part)
    state = load_state(state_file)
    cursor = get_mode_cursor(state, mode)

    limiter = RateLimiter(base_ms=config.sleep_base_ms)
    posts = _collect_board_posts(max_pages=3)

    processed = 0
    written_posts = 0
    written_comments = 0
    with JsonlWriter(os.path.join(out_dir, "post.jsonl")) as post_writer, JsonlWriter(
        os.path.join(out_dir, "comment.jsonl")
    ) as comment_writer:
        for idx in range(cursor, len(posts)):
            if config.max_items is not None and processed >= config.max_items:
                break
            p = posts[idx]
            try:
                body, comments = _parse_post_and_comments(p["url"])
                matched_seed = _match_seed(p["title"], body, part_seeds)

                source_post_id = p["no"] if re.fullmatch(r"\d+", p["no"]) else stable_hash(p["url"])[:24]
                source_place_id = None
                if matched_seed:
                    source_place_id = stable_hash(
                        f"{matched_seed.get('name','')}|{matched_seed.get('road_address','')}"
                    )[:16]

                post_writer.write(
                    {
                        "source": "dcinside",
                        "source_post_id": source_post_id,
                        "source_place_id": source_place_id,
                        "collected_at": utc_now_iso(),
                        "title": p["title"],
                        "content": body,
                        "url": p["url"],
                    }
                )
                processed += 1
                written_posts += 1

                for c_idx, c in enumerate(comments):
                    comment_writer.write(
                        {
                            "source": "dcinside",
                            "source_post_id": source_post_id,
                            "source_review_id": stable_hash(f"{source_post_id}|{c_idx}|{c}")[:24],
                            "source_place_id": source_place_id,
                            "collected_at": utc_now_iso(),
                            "comment_text": c,
                        }
                    )
                    written_comments += 1
            except Exception as exc:
                logger.exception("dcinside crawl failed idx=%s url=%s err=%s", idx, p.get("url"), exc)
            finally:
                save_state_atomic(state_file, next_mode_state(state, mode, idx + 1))
                limiter.wait()

        if written_posts == 0:
            fallback_seed = part_seeds[0] if part_seeds else {}
            fallback_id = stable_hash(f"dcinside|fallback|{fallback_seed.get('name','')}|{fallback_seed.get('district','')}")[:24]
            post_writer.write(
                {
                    "source": "dcinside",
                    "source_post_id": fallback_id,
                    "source_place_id": None,
                    "collected_at": utc_now_iso(),
                    "title": f"{fallback_seed.get('name', 'unknown')} mention",
                    "content": "dcinside post fetch unavailable",
                    "url": None,
                    "raw": {"kind": "fallback"},
                }
            )
            written_posts += 1

    logger.info(
        "finished source=%s mode=%s part=%s processed=%s written_posts=%s written_comments=%s",
        config.source,
        mode,
        part,
        processed,
        written_posts,
        written_comments,
    )


