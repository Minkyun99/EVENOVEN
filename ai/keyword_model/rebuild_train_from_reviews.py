# -*- coding: utf-8 -*-
"""
rebuild_train_from_reviews.py

base_keywords.json + new_keyword.json + alias_keywords.json + bakery_data_batch_20260319.jsonl
→ train 폴더용 매장 JSON 생성

출력 예시:
train/
  PIEGARDEN.json
  햇님.json
  ...

각 파일 스키마:
{
  "place_name": "...",
  "keywords": {
    "menu": [...],
    "taste": [...],
    "texture": [...],
    "topping": [...],
    "store": [...]
  },
  "keyword_stats": { ... },
  "review_keywords": [...],
  "reviews": [...],
  "meta": { ... }
}

실행 예:
python rebuild_train_from_reviews.py \
  --base_keywords base_keywords.json \
  --new_keywords new_keyword.json \
  --alias_keywords alias_keywords.json \
  --input_jsonl bakery_data_batch_20260319.jsonl \
  --output_dir train
"""

import os
import re
import json
import html
import math
import argparse
import unicodedata
from collections import defaultdict, Counter
from typing import Any, Dict, List, Tuple, Iterable, Optional


# ============================================================
# 기본 설정
# ============================================================

CATEGORY_KEYS = ["menu", "taste", "texture", "topping", "store"]

GLOBAL_BLOCKLIST = {
    "빵", "디저트", "베이커리", "카페", "빵집", "맛집",
    "메뉴", "종류", "분위기", "인테리어", "커피", "음료",
    "좋다", "좋아요", "맛있다", "맛있어요", "최고", "존맛",
    "가성비", "서비스", "친절", "웨이팅", "주문", "오픈",
}

# 기본 canonical 보조 규칙
# alias_keywords.json이 우선이고, 아래는 코드 내부 보조 규칙으로만 사용
SEMANTIC_CANONICAL_MAP = {
    # texture
    "쫄깃": "쫄깃한",
    "쫀득": "쫀득한",
    "쫀득쫀득": "쫀득한",
    "바삭": "바삭한",
    "겉바속촉": "겉바속촉",
    "겉바속쫀": "겉바속쫀",
    "꾸덕": "꾸덕한",
    "촉촉": "촉촉한",
    "폭신": "폭신한",
    "부드러움": "부드러운",
    "부드럽": "부드러운",

    # taste
    "초콜릿": "초코맛",
    "진한 초콜릿": "초코맛",
    "초코": "초코맛",
    "초코향": "초코맛",
    "버터": "버터맛",
    "버터 풍미": "버터맛",
    "고소": "고소한",
    "달콤": "달콤한",
    "달달": "달콤한",
    "상큼": "상큼한",
    "새콤달콤": "새콤달콤한",

    # topping
    "우유크림": "우유 크림",
    "그릭요거트": "그릭 요거트",
    "굵은소금": "소금",
    "녹인 버터": "버터",
    "버터크림": "버터 크림",
    "피스타치오크림": "피스타치오 크림",
    "말차크림": "말차 크림",
    "마시멜로우": "마시멜로",
    "마쉬멜로": "마시멜로",
    "마쉬멜로우": "마시멜로",

    # bakery orthography
    "패스츄리": "페스츄리",
    "패스추리": "페스츄리",
    "크루아상": "크로와상",
    "크로아상": "크로와상",
    "크롸상": "크로와상",
    "에그타르트지": "에그타르트",
    "에그타르트지층": "에그타르트",
    "브륄레파이": "크림브륄레 파이",
    "크림브륄레파이": "크림브륄레 파이",
    "두바이 초콜릿": "두바이초콜릿",
    "상하이버터떡": "상하이 버터떡",

    # store
    "주차가능": "주차 가능",
    "주차가능함": "주차 가능",
    "친절함": "친절해요",
    "사진잘나옴": "사진 예뻐요",
    "사진 잘 나옴": "사진 예뻐요",
    "공부하기좋음": "공부하기 좋음",
    "좌석 넓음": "좌석 넓음",
    "공간 넓음": "공간 넓음",
    "매장 넓음": "공간 넓음",
    "쾌적함": "쾌적한 공간",
    "청결함": "매장이 청결해요",
}

REVIEW_KEYWORD_TO_CANONICAL = {
    "빵이 맛있어요": None,
    "커피가 맛있어요": None,
    "특별한 메뉴가 있어요": "특별한 메뉴",
    "친절해요": "친절해요",
    "매장이 청결해요": "매장이 청결해요",
    "인테리어가 멋져요": "인테리어가 좋아요",
    "가성비가 좋아요": "가성비 좋아요",
    "주차하기 편해요": "주차 가능",
    "대화하기 좋아요": "대화하기 좋아요",
    "혼자 가기 좋아요": "혼자 가기 좋아요",
    "매장이 넓어요": "공간 넓음",
    "포장하기 좋아요": "포장 좋아요",
}

NEGATIVE_PATTERNS = [
    r"안\s?맛",
    r"안\s?먹",
    r"별로",
    r"그냥",
    r"쏘쏘",
    r"아쉽",
    r"실망",
    r"비추",
    r"추천\s?안",
    r"맛없",
    r"느끼",
    r"과하",
    r"너무\s?달",
    r"달기만",
    r"안\s?바삭",
    r"안\s?쫄깃",
    r"안\s?촉촉",
]

PREFIX_MODIFIERS = {
    "진한", "깊은", "은은한", "고소한", "달콤한", "달달한", "새콤한", "새콤달콤한",
    "쌉싸름한", "씁쓸한", "매콤한", "향긋한", "부드러운", "아주", "정말", "너무",
    "엄청", "완전", "리얼", "찐", "정통", "고급", "프리미엄", "클래식", "특제",
    "시그니처", "유명한", "맛있는"
}

SUFFIX_MODIFIERS = {
    "맛", "풍미", "향", "느낌", "스타일", "버전", "토핑"
}

ENDING_PATTERNS = [
    (r"해요$", ""),
    (r"했어요$", ""),
    (r"합니다$", ""),
    (r"한$", ""),
    (r"함$", ""),
    (r"스러운$", ""),
    (r"스럽다$", ""),
]

DEFAULT_THRESHOLDS = {
    "menu": {
        "min_positive_reviews": 1,
        "min_mentions": 1,
        "min_ratio": 0.00,
    },
    "topping": {
        "min_positive_reviews": 1,
        "min_mentions": 1,
        "min_ratio": 0.00,
    },
    "taste": {
        "min_positive_reviews": 2,
        "min_mentions": 2,
        "min_ratio": 0.02,
    },
    "texture": {
        "min_positive_reviews": 2,
        "min_mentions": 2,
        "min_ratio": 0.02,
    },
    "store": {
        "min_positive_reviews": 1,
        "min_mentions": 1,
        "min_ratio": 0.00,
    },
}


# ============================================================
# 유틸
# ============================================================

def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, data: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def iter_jsonl(path: str) -> Iterable[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception as e:
                print(f"[WARN] jsonl parse 실패 line={line_no}: {e}")


def clean_filename(name: str) -> str:
    name = str(name).strip()
    name = re.sub(r'[\\/:*?"<>|]+', "_", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name[:150] if name else "unknown_store"


def html_unescape(text: str) -> str:
    return html.unescape(text or "")


def clean_text(text: str) -> str:
    text = html_unescape(str(text or ""))
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[\u200b\ufeff\xa0]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_keyword(text: str) -> str:
    if not text:
        return ""
    text = clean_text(text).lower()
    text = re.sub(r"[^0-9a-z가-힣\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    for pattern, repl in ENDING_PATTERNS:
        text = re.sub(pattern, repl, text)

    return text.replace(" ", "")


def normalize_tokens(text: str) -> List[str]:
    text = clean_text(text).lower()
    text = re.sub(r"[^0-9a-z가-힣\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return [t for t in text.split() if t]


def strip_modifiers(text: str) -> str:
    if not text:
        return ""
    tokens = normalize_tokens(text)
    if not tokens:
        return ""

    filtered = [tok for tok in tokens if tok not in PREFIX_MODIFIERS]
    if not filtered:
        filtered = tokens

    joined = " ".join(filtered).strip()

    for suf in SUFFIX_MODIFIERS:
        if joined.endswith(" " + suf):
            joined = joined[:-(len(suf) + 1)].strip()

    return joined


def canonicalize_keyword(text: str) -> str:
    raw = clean_text(text)
    if not raw:
        return ""

    if raw in SEMANTIC_CANONICAL_MAP:
        return SEMANTIC_CANONICAL_MAP[raw]

    raw_norm = normalize_keyword(raw)
    for alias, canonical in SEMANTIC_CANONICAL_MAP.items():
        if normalize_keyword(alias) == raw_norm:
            return canonical

    raw_stripped = strip_modifiers(raw)
    raw_stripped_norm = normalize_keyword(raw_stripped)
    for alias, canonical in SEMANTIC_CANONICAL_MAP.items():
        if normalize_keyword(strip_modifiers(alias)) == raw_stripped_norm and raw_stripped_norm:
            return canonical

    return raw


def normalize_review_for_match(text: str) -> str:
    text = clean_text(text).lower()
    text = re.sub(r"[^0-9a-z가-힣\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def collapse_for_substring(text: str) -> str:
    return re.sub(r"\s+", "", normalize_review_for_match(text))


def has_negative_context(text: str, keyword: str) -> bool:
    norm = normalize_review_for_match(text)
    norm_flat = norm.replace(" ", "")
    kw_norm = normalize_keyword(keyword)
    if not kw_norm:
        return False

    positions = []
    start = 0
    while True:
        idx = norm_flat.find(kw_norm, start)
        if idx == -1:
            break
        positions.append(idx)
        start = idx + max(1, len(kw_norm))

    if not positions:
        return False

    for idx in positions:
        left = max(0, idx - 20)
        right = min(len(norm_flat), idx + len(kw_norm) + 20)
        window = norm_flat[left:right]
        for pat in NEGATIVE_PATTERNS:
            if re.search(pat.replace(r"\s?", ""), window):
                return True

    return False


def count_non_overlapping(text: str, keyword: str) -> int:
    t = collapse_for_substring(text)
    k = normalize_keyword(keyword)
    if not t or not k:
        return 0

    count = 0
    start = 0
    while True:
        idx = t.find(k, start)
        if idx == -1:
            break
        count += 1
        start = idx + len(k)
    return count


def safe_ratio(n: int, d: int) -> float:
    if d <= 0:
        return 0.0
    return n / d


def dedup_preserve_order(items: List[str]) -> List[str]:
    seen = set()
    out = []
    for x in items:
        x = clean_text(str(x))
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def is_generic_keyword(kw: str) -> bool:
    kw_norm = normalize_keyword(kw)
    if not kw_norm:
        return True
    if kw_norm in {normalize_keyword(x) for x in GLOBAL_BLOCKLIST}:
        return True
    if re.fullmatch(r"\d+", kw_norm):
        return True
    if len(kw_norm) <= 1:
        return True
    return False


# ============================================================
# alias 설정 로딩
# ============================================================

def load_alias_config(path: Optional[str]) -> Dict[str, Dict[str, List[str]]]:
    if not path or not os.path.exists(path):
        return {cat: {} for cat in CATEGORY_KEYS}

    data = load_json(path)
    out: Dict[str, Dict[str, List[str]]] = {cat: {} for cat in CATEGORY_KEYS}

    for cat in CATEGORY_KEYS:
        block = data.get(cat, {}) or {}
        if not isinstance(block, dict):
            continue

        for canonical_raw, aliases_raw in block.items():
            canonical = clean_text(canonical_raw)
            if not canonical:
                continue
            if canonical.lower() == "none":
                continue

            alias_list = []
            for x in aliases_raw or []:
                alias = clean_text(x)
                if alias and alias.lower() != "none":
                    alias_list.append(alias)

            canonical = canonicalize_keyword(canonical)
            if not canonical or is_generic_keyword(canonical):
                continue

            out[cat][canonical] = dedup_preserve_order(alias_list)

    return out


def build_alias_lookup(
    alias_cfg: Dict[str, Dict[str, List[str]]]
) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, str]]:
    alias_norm_to_canonical: Dict[str, str] = {}
    alias_stripped_norm_to_canonical: Dict[str, str] = {}
    alias_canonical_to_cat: Dict[str, str] = {}

    for cat in CATEGORY_KEYS:
        for canonical, aliases in alias_cfg.get(cat, {}).items():
            can = clean_text(canonical)
            if not can:
                continue

            alias_canonical_to_cat[can] = cat

            can_norm = normalize_keyword(can)
            if can_norm:
                alias_norm_to_canonical[can_norm] = can

            can_strip_norm = normalize_keyword(strip_modifiers(can))
            if can_strip_norm:
                alias_stripped_norm_to_canonical[can_strip_norm] = can

            for alias in aliases:
                alias_norm = normalize_keyword(alias)
                if alias_norm:
                    alias_norm_to_canonical[alias_norm] = can

                alias_strip_norm = normalize_keyword(strip_modifiers(alias))
                if alias_strip_norm:
                    alias_stripped_norm_to_canonical[alias_strip_norm] = can

    return alias_norm_to_canonical, alias_stripped_norm_to_canonical, alias_canonical_to_cat


# ============================================================
# 키워드 설정 로딩
# ============================================================

def load_keyword_config(
    base_path: str,
    new_path: str,
    alias_path: Optional[str] = None,
) -> Tuple[
    Dict[str, List[str]],
    Dict[str, str],
    Dict[str, str],
    Dict[str, str],
    Dict[str, Dict[str, List[str]]],
]:
    base_cfg = load_json(base_path)
    new_cfg = load_json(new_path) if os.path.exists(new_path) else {}

    alias_cfg = load_alias_config(alias_path)
    alias_norm_to_canonical, alias_stripped_norm_to_canonical, alias_canonical_to_cat = build_alias_lookup(alias_cfg)

    kw_by_cat: Dict[str, List[str]] = {cat: [] for cat in CATEGORY_KEYS}

    for cat in CATEGORY_KEYS:
        base_vals = base_cfg.get(cat, []) or []
        new_vals = new_cfg.get(cat, []) or []
        alias_vals = list((alias_cfg.get(cat, {}) or {}).keys())

        merged = []
        for kw in base_vals + new_vals + alias_vals:
            kw = clean_text(kw)
            if not kw:
                continue

            kw_norm = normalize_keyword(kw)
            if kw_norm in alias_norm_to_canonical:
                kw = alias_norm_to_canonical[kw_norm]
            else:
                kw = canonicalize_keyword(kw)

            if not kw or is_generic_keyword(kw):
                continue
            merged.append(kw)

        kw_by_cat[cat] = dedup_preserve_order(merged)

    base_all = base_cfg.get("all_keywords", []) or []
    new_all = new_cfg.get("all_keywords", []) or []
    known_by_cat_norm = {
        normalize_keyword(kw): cat
        for cat, kws in kw_by_cat.items()
        for kw in kws
    }

    for kw in base_all + new_all:
        can = clean_text(kw)
        if not can:
            continue

        can_norm = normalize_keyword(can)
        if can_norm in alias_norm_to_canonical:
            can = alias_norm_to_canonical[can_norm]
        else:
            can = canonicalize_keyword(can)

        n = normalize_keyword(can)
        if not can or not n or n in known_by_cat_norm or is_generic_keyword(can):
            continue

        inferred_cat = alias_canonical_to_cat.get(can, "menu")
        kw_by_cat[inferred_cat].append(can)
        known_by_cat_norm[n] = inferred_cat

    for cat in CATEGORY_KEYS:
        kw_by_cat[cat] = dedup_preserve_order(kw_by_cat[cat])

    kw2cat: Dict[str, str] = {}
    norm2canonical: Dict[str, str] = {}
    stripped_norm2canonical: Dict[str, str] = {}

    for cat in CATEGORY_KEYS:
        for kw in kw_by_cat[cat]:
            kw2cat[kw] = cat
            norm2canonical[normalize_keyword(kw)] = kw

            stripped = strip_modifiers(kw)
            if stripped:
                stripped_norm2canonical[normalize_keyword(stripped)] = kw

    for alias, canonical in SEMANTIC_CANONICAL_MAP.items():
        canonical = canonicalize_keyword(canonical)
        alias_norm = normalize_keyword(alias)
        if alias_norm:
            norm2canonical[alias_norm] = canonical

        alias_stripped_norm = normalize_keyword(strip_modifiers(alias))
        if alias_stripped_norm:
            stripped_norm2canonical[alias_stripped_norm] = canonical

    for norm_key, canonical in alias_norm_to_canonical.items():
        norm2canonical[norm_key] = canonical

    for stripped_key, canonical in alias_stripped_norm_to_canonical.items():
        stripped_norm2canonical[stripped_key] = canonical

    return kw_by_cat, kw2cat, norm2canonical, stripped_norm2canonical, alias_cfg


# ============================================================
# 룰 기반 매칭 준비
# ============================================================

def build_match_units(
    kw_by_cat: Dict[str, List[str]],
    alias_cfg: Dict[str, Dict[str, List[str]]],
) -> Dict[str, List[Tuple[str, str]]]:
    """
    카테고리별 매칭 유닛:
    [(canonical_keyword, surface_form), ...]
    """
    out: Dict[str, List[Tuple[str, str]]] = {cat: [] for cat in CATEGORY_KEYS}

    for cat in CATEGORY_KEYS:
        seen = set()

        for canonical in kw_by_cat.get(cat, []):
            candidates = [canonical]
            candidates.extend((alias_cfg.get(cat, {}) or {}).get(canonical, []))

            for surface in candidates:
                canonical_clean = clean_text(canonical)
                surface_clean = clean_text(surface)
                key = (canonical_clean, surface_clean)
                if not canonical_clean or not surface_clean or key in seen:
                    continue
                seen.add(key)
                out[cat].append((canonical_clean, surface_clean))

    return out


def review_contains_keyword(review_text: str, keyword: str) -> Tuple[bool, int]:
    if not review_text or not keyword:
        return False, 0

    mentions = count_non_overlapping(review_text, keyword)
    if mentions <= 0:
        return False, 0

    if has_negative_context(review_text, keyword):
        return False, 0

    return True, mentions


def extract_keywords_from_single_review(
    review_text: str,
    match_units: Dict[str, List[Tuple[str, str]]],
) -> Dict[str, Dict[str, int]]:
    result: Dict[str, Dict[str, int]] = {cat: {} for cat in CATEGORY_KEYS}
    if not review_text:
        return result

    review_text = clean_text(review_text)

    for cat, rows in match_units.items():
        for canonical_kw, surface_form in rows:
            hit, mentions = review_contains_keyword(review_text, surface_form)
            if hit:
                result[cat][canonical_kw] = result[cat].get(canonical_kw, 0) + mentions

    return result


def extract_store_signals_from_review_keywords(review_keywords: List[Dict[str, Any]]) -> Dict[str, int]:
    stats = defaultdict(int)

    for row in review_keywords or []:
        kw = clean_text(str(row.get("keyword", "")).strip('"').strip())
        cnt = int(row.get("count", 0) or 0)
        if not kw or cnt <= 0:
            continue

        mapped = REVIEW_KEYWORD_TO_CANONICAL.get(kw, None)
        if mapped:
            stats[mapped] += cnt

    return dict(stats)


# ============================================================
# 매장 단위 집계
# ============================================================

def make_keyword_stats_for_store(
    store_obj: Dict[str, Any],
    match_units: Dict[str, List[Tuple[str, str]]],
    kw2cat: Dict[str, str],
    thresholds: Dict[str, Dict[str, float]],
    keep_existing_keywords: bool = True,
) -> Tuple[Dict[str, List[str]], Dict[str, Any], List[Dict[str, Any]]]:
    reviews = store_obj.get("reviews", []) or []
    review_keywords = store_obj.get("review_keywords", []) or []
    existing_keywords = store_obj.get("keywords", []) or []

    review_hits_debug: List[Dict[str, Any]] = []

    mention_count_by_kw = Counter()
    positive_review_count_by_kw = Counter()

    valid_review_count = 0

    for idx, review in enumerate(reviews):
        text = clean_text(review.get("review_content", ""))
        if not text:
            continue

        valid_review_count += 1
        hit_map = extract_keywords_from_single_review(text, match_units)

        flat_hits = []
        for cat in CATEGORY_KEYS:
            for kw, mentions in hit_map[cat].items():
                mention_count_by_kw[kw] += mentions
                positive_review_count_by_kw[kw] += 1
                flat_hits.append({
                    "keyword": kw,
                    "category": cat,
                    "mentions": mentions,
                })

        review_hits_debug.append({
            "review_index": idx,
            "review_preview": text[:120],
            "hits": flat_hits,
        })

    store_signal_counts = extract_store_signals_from_review_keywords(review_keywords)
    for store_kw, cnt in store_signal_counts.items():
        mention_count_by_kw[store_kw] += cnt
        positive_review_count_by_kw[store_kw] += max(1, math.ceil(cnt / 10))

    keyword_stats: Dict[str, Any] = {}

    for kw, mentions in mention_count_by_kw.items():
        cat = kw2cat.get(kw, "menu")
        pos_reviews = positive_review_count_by_kw[kw]
        ratio = safe_ratio(pos_reviews, valid_review_count)

        keyword_stats[kw] = {
            "category": cat,
            "mention_count": int(mentions),
            "positive_review_count": int(pos_reviews),
            "review_ratio": round(ratio, 4),
            "source": "review_text_and_review_keywords" if cat == "store" and kw in store_signal_counts else "review_text",
        }

    final_keywords_by_cat: Dict[str, List[str]] = {cat: [] for cat in CATEGORY_KEYS}

    if keep_existing_keywords:
        if isinstance(existing_keywords, dict):
            for cat in CATEGORY_KEYS:
                for kw in existing_keywords.get(cat, []) or []:
                    can = canonicalize_keyword(kw)
                    if not can or is_generic_keyword(can):
                        continue

                    resolved_cat = kw2cat.get(can, cat)
                    if can not in keyword_stats:
                        keyword_stats[can] = {
                            "category": resolved_cat,
                            "mention_count": 0,
                            "positive_review_count": 0,
                            "review_ratio": 0.0,
                            "source": "existing_keywords",
                        }
                    final_keywords_by_cat[resolved_cat].append(can)
        else:
            for kw in existing_keywords:
                can = canonicalize_keyword(kw)
                if not can or is_generic_keyword(can):
                    continue

                cat = kw2cat.get(can, "menu")
                if can not in keyword_stats:
                    keyword_stats[can] = {
                        "category": cat,
                        "mention_count": 0,
                        "positive_review_count": 0,
                        "review_ratio": 0.0,
                        "source": "existing_keywords",
                    }
                final_keywords_by_cat[cat].append(can)

    for kw, stat in keyword_stats.items():
        cat = stat["category"]
        rule = thresholds.get(cat, thresholds["menu"])

        if (
            stat["positive_review_count"] >= rule["min_positive_reviews"]
            and stat["mention_count"] >= rule["min_mentions"]
            and stat["review_ratio"] >= rule["min_ratio"]
        ):
            final_keywords_by_cat[cat].append(kw)

    for cat in CATEGORY_KEYS:
        final_keywords_by_cat[cat] = dedup_preserve_order(final_keywords_by_cat[cat])
        final_keywords_by_cat[cat] = sorted(final_keywords_by_cat[cat])

    return final_keywords_by_cat, keyword_stats, review_hits_debug


# ============================================================
# 출력 JSON 생성
# ============================================================

def build_output_store_json(
    store_obj: Dict[str, Any],
    final_keywords_by_cat: Dict[str, List[str]],
    keyword_stats: Dict[str, Any],
    review_hits_debug: List[Dict[str, Any]],
) -> Dict[str, Any]:
    place_name = clean_text(store_obj.get("place_name", ""))

    return {
        "place_name": place_name,
        "keywords": final_keywords_by_cat,
        "keyword_stats": keyword_stats,
        "review_keywords": store_obj.get("review_keywords", []) or [],
        "reviews": store_obj.get("reviews", []) or [],
        "meta": {
            "generated_by": "rebuild_train_from_reviews.py",
            "review_count": len(store_obj.get("reviews", []) or []),
            "review_hits_debug_count": len(review_hits_debug),
        },
    }


# ============================================================
# 전체 실행
# ============================================================

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base_keywords", type=str, default="base_keywords.json")
    parser.add_argument("--new_keywords", type=str, default="new_keyword.json")
    parser.add_argument("--alias_keywords", type=str, default="alias_keywords.json")
    parser.add_argument("--input_jsonl", type=str, required=True)
    parser.add_argument("--output_dir", type=str, default="train")

    parser.add_argument("--keep_existing_keywords", action="store_true", default=True)
    parser.add_argument("--no_keep_existing_keywords", action="store_true")

    parser.add_argument("--debug_hits_jsonl", type=str, default=None)
    parser.add_argument("--summary_json", type=str, default="train_rebuild_summary.json")

    parser.add_argument("--menu_min_reviews", type=int, default=DEFAULT_THRESHOLDS["menu"]["min_positive_reviews"])
    parser.add_argument("--menu_min_mentions", type=int, default=DEFAULT_THRESHOLDS["menu"]["min_mentions"])

    parser.add_argument("--topping_min_reviews", type=int, default=DEFAULT_THRESHOLDS["topping"]["min_positive_reviews"])
    parser.add_argument("--topping_min_mentions", type=int, default=DEFAULT_THRESHOLDS["topping"]["min_mentions"])

    parser.add_argument("--taste_min_reviews", type=int, default=DEFAULT_THRESHOLDS["taste"]["min_positive_reviews"])
    parser.add_argument("--taste_min_mentions", type=int, default=DEFAULT_THRESHOLDS["taste"]["min_mentions"])

    parser.add_argument("--texture_min_reviews", type=int, default=DEFAULT_THRESHOLDS["texture"]["min_positive_reviews"])
    parser.add_argument("--texture_min_mentions", type=int, default=DEFAULT_THRESHOLDS["texture"]["min_mentions"])

    parser.add_argument("--store_min_reviews", type=int, default=DEFAULT_THRESHOLDS["store"]["min_positive_reviews"])
    parser.add_argument("--store_min_mentions", type=int, default=DEFAULT_THRESHOLDS["store"]["min_mentions"])

    args = parser.parse_args()

    keep_existing_keywords = False if args.no_keep_existing_keywords else args.keep_existing_keywords

    thresholds = {
        "menu": {
            "min_positive_reviews": args.menu_min_reviews,
            "min_mentions": args.menu_min_mentions,
            "min_ratio": DEFAULT_THRESHOLDS["menu"]["min_ratio"],
        },
        "topping": {
            "min_positive_reviews": args.topping_min_reviews,
            "min_mentions": args.topping_min_mentions,
            "min_ratio": DEFAULT_THRESHOLDS["topping"]["min_ratio"],
        },
        "taste": {
            "min_positive_reviews": args.taste_min_reviews,
            "min_mentions": args.taste_min_mentions,
            "min_ratio": DEFAULT_THRESHOLDS["taste"]["min_ratio"],
        },
        "texture": {
            "min_positive_reviews": args.texture_min_reviews,
            "min_mentions": args.texture_min_mentions,
            "min_ratio": DEFAULT_THRESHOLDS["texture"]["min_ratio"],
        },
        "store": {
            "min_positive_reviews": args.store_min_reviews,
            "min_mentions": args.store_min_mentions,
            "min_ratio": DEFAULT_THRESHOLDS["store"]["min_ratio"],
        },
    }

    os.makedirs(args.output_dir, exist_ok=True)

    kw_by_cat, kw2cat, _, _, alias_cfg = load_keyword_config(
        base_path=args.base_keywords,
        new_path=args.new_keywords,
        alias_path=args.alias_keywords,
    )
    match_units = build_match_units(kw_by_cat, alias_cfg)

    total_stores = 0
    total_reviews = 0
    label_counter = Counter()
    category_counter = Counter()
    debug_rows = []

    for store_obj in iter_jsonl(args.input_jsonl):
        total_stores += 1
        total_reviews += len(store_obj.get("reviews", []) or [])

        final_keywords_by_cat, keyword_stats, review_hits_debug = make_keyword_stats_for_store(
            store_obj=store_obj,
            match_units=match_units,
            kw2cat=kw2cat,
            thresholds=thresholds,
            keep_existing_keywords=keep_existing_keywords,
        )

        out_obj = build_output_store_json(
            store_obj=store_obj,
            final_keywords_by_cat=final_keywords_by_cat,
            keyword_stats=keyword_stats,
            review_hits_debug=review_hits_debug,
        )

        place_name = out_obj["place_name"] or f"store_{total_stores}"
        out_path = os.path.join(args.output_dir, clean_filename(place_name) + ".json")
        save_json(out_path, out_obj)

        for cat in CATEGORY_KEYS:
            for kw in final_keywords_by_cat.get(cat, []):
                label_counter[kw] += 1
                category_counter[cat] += 1

        if args.debug_hits_jsonl:
            debug_rows.append({
                "place_name": place_name,
                "keywords": final_keywords_by_cat,
                "keyword_stats": keyword_stats,
                "review_hits_debug": review_hits_debug,
            })

        if total_stores % 100 == 0:
            print(f"[INFO] processed stores: {total_stores}")

    if args.debug_hits_jsonl:
        with open(args.debug_hits_jsonl, "w", encoding="utf-8") as f:
            for row in debug_rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    summary = {
        "input_jsonl": args.input_jsonl,
        "output_dir": args.output_dir,
        "total_stores": total_stores,
        "total_reviews": total_reviews,
        "keyword_vocab_size_used": sum(len(v) for v in kw_by_cat.values()),
        "labels_generated_unique": len(label_counter),
        "top_50_labels": label_counter.most_common(50),
        "category_distribution": dict(category_counter),
        "thresholds": thresholds,
        "keep_existing_keywords": keep_existing_keywords,
        "alias_keywords_path": args.alias_keywords,
    }
    save_json(args.summary_json, summary)

    print("=" * 70)
    print("[완료] train 폴더 JSON 생성 완료")
    print(f" - input_jsonl: {args.input_jsonl}")
    print(f" - output_dir : {args.output_dir}")
    print(f" - total_stores: {total_stores}")
    print(f" - total_reviews: {total_reviews}")
    print(f" - labels_generated_unique: {len(label_counter)}")
    print(f" - alias_keywords: {args.alias_keywords}")
    print(f" - summary_json: {args.summary_json}")
    if args.debug_hits_jsonl:
        print(f" - debug_hits_jsonl: {args.debug_hits_jsonl}")
    print("=" * 70)


if __name__ == "__main__":
    main()