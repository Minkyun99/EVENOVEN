# model.py
# ------------------------------------------------------------
# KoELECTRA 멀티라벨 키워드 추출 모델 (빵집/카페 리뷰용)
# v2
# - 리뷰 단위 과라벨링 완화
# - 희소 라벨 제거(min_label_freq)
# - 기존 checkpoint warm-start 지원
# - global threshold sweep
# - category별 threshold 자동 tuning
# - numpy 변환 안정화(.tolist() 경유)
# ------------------------------------------------------------

import os
import re
import json
import random
import argparse
import logging
from typing import List, Dict, Any, Tuple, Optional

import numpy as np
import torch
from torch import nn
from torch.utils.data import Dataset, DataLoader
import torch.nn.functional as F

from transformers import AutoTokenizer, AutoModel
from sklearn.metrics import precision_recall_fscore_support

# ============================================================
# 0. 기본 설정
# ============================================================

BASE_MODEL_NAME = "monologg/koelectra-base-v3-discriminator"

DEFAULT_BASE_KEYWORD_PATH = "base_keywords.json"
DEFAULT_NEW_KEYWORD_PATH = "new_keyword.json"
DEFAULT_TRAIN_DIR = "train"
DEFAULT_TEST_DIR = "test"
DEFAULT_CHECKPOINT_PATH = "best_koelectra_model_retrained_v2.pth"
DEFAULT_DESSERT_META_PATH = "dessert_en.json"
DEFAULT_ALIAS_KEYWORD_PATH = "alias_keywords.json"

MAX_SEQ_LEN = 256
BATCH_SIZE = 16
EPOCHS = 5

# warm-start 안정화용
BASE_LR = 1e-5
HEAD_LR = 5e-5

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

DEFAULT_THRESHOLDS_BY_CAT = {
    "menu": 0.50,
    "taste": 0.50,
    "texture": 0.50,
    "topping": 0.50,
    "store": 0.50,
}


# ============================================================
# Logging
# ============================================================

def setup_logger(log_file: Optional[str] = None) -> logging.Logger:
    logger = logging.getLogger("keyword_model")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")

    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(sh)

    if log_file:
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)

    return logger


# ============================================================
# 1. 시드 & JSON 유틸
# ============================================================

def set_seed(seed: int = 42):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_json_loose(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    return json.loads(text)


def save_json(data: Any, path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ============================================================
# 2. 키워드 설정
# ============================================================

def normalize_text_key(s: str) -> str:
    if not isinstance(s, str):
        return ""
    s = s.strip().lower()
    s = re.sub(r"\s+", "", s)
    return s


def load_alias_keywords(
    alias_path: Optional[str],
    logger: logging.Logger,
) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, Dict[str, List[str]]], Dict[str, List[str]]]:
    alias_to_canonical: Dict[str, str] = {}
    canonical_to_category: Dict[str, str] = {}
    alias_debug: Dict[str, Dict[str, List[str]]] = {}
    canonical_to_surfaces: Dict[str, List[str]] = {}

    if not alias_path:
        logger.info("ℹ️ alias_keywords 미사용")
        return alias_to_canonical, canonical_to_category, alias_debug, canonical_to_surfaces

    if not os.path.exists(alias_path):
        logger.warning(f"⚠️ alias_keywords 파일 없음: {alias_path}")
        return alias_to_canonical, canonical_to_category, alias_debug, canonical_to_surfaces

    try:
        alias_cfg = load_json_loose(alias_path)
    except Exception as e:
        logger.warning(f"⚠️ alias_keywords 로드 실패: {e}")
        return alias_to_canonical, canonical_to_category, alias_debug, canonical_to_surfaces

    if not isinstance(alias_cfg, dict):
        logger.warning("⚠️ alias_keywords 형식이 dict가 아닙니다.")
        return alias_to_canonical, canonical_to_category, alias_debug, canonical_to_surfaces

    dup_aliases = []

    for cat, mapping in alias_cfg.items():
        if not isinstance(mapping, dict):
            continue

        alias_debug[cat] = {}

        for canonical, aliases in mapping.items():
            if not isinstance(canonical, str):
                continue

            canonical = canonical.strip()
            canonical_norm = normalize_text_key(canonical)
            if not canonical_norm or canonical == "None":
                continue

            canonical_to_category[canonical] = cat
            canonical_to_surfaces.setdefault(canonical, [])
            if canonical not in canonical_to_surfaces[canonical]:
                canonical_to_surfaces[canonical].append(canonical)
            alias_debug[cat][canonical] = []

            prev = alias_to_canonical.get(canonical_norm)
            if prev and prev != canonical:
                dup_aliases.append((canonical, canonical, prev))
            alias_to_canonical[canonical_norm] = canonical

            if not isinstance(aliases, list):
                continue

            for alias in aliases:
                if not isinstance(alias, str):
                    continue
                alias = alias.strip()
                alias_norm = normalize_text_key(alias)
                if not alias_norm or alias == "None":
                    continue

                prev = alias_to_canonical.get(alias_norm)
                if prev and prev != canonical:
                    dup_aliases.append((alias, canonical, prev))

                alias_to_canonical[alias_norm] = canonical
                alias_debug[cat][canonical].append(alias)
                if alias not in canonical_to_surfaces[canonical]:
                    canonical_to_surfaces[canonical].append(alias)

    logger.info("============================================================")
    logger.info("🧩 alias_keywords 로드 완료")
    logger.info(f"  - canonical 수: {len(canonical_to_category)}")
    logger.info(f"  - alias 포함 총 표면형 수: {len(alias_to_canonical)}")
    if dup_aliases:
        logger.warning(f"⚠️ alias 충돌 수: {len(dup_aliases)}")
        logger.warning(f"⚠️ alias 충돌 예시(앞 20개): {dup_aliases[:20]}")
    logger.info("============================================================")

    return alias_to_canonical, canonical_to_category, alias_debug, canonical_to_surfaces


def canonicalize_keyword(kw: str, alias_to_canonical: Dict[str, str]) -> str:
    if not isinstance(kw, str):
        return ""
    kw = kw.strip()
    if not kw:
        return ""
    return alias_to_canonical.get(normalize_text_key(kw), kw)


def canonicalize_keywords(keywords: List[str], alias_to_canonical: Dict[str, str]) -> List[str]:
    out = []
    seen = set()
    for kw in keywords:
        canon = canonicalize_keyword(kw, alias_to_canonical)
        if canon and canon not in seen:
            seen.add(canon)
            out.append(canon)
    return sorted(out)


def _flatten_keyword_dict(kw_dict: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    if not isinstance(kw_dict, dict):
        return out

    for v in kw_dict.values():
        if isinstance(v, list):
            out.extend([x for x in v if isinstance(x, str)])
        elif isinstance(v, dict):
            fk = v.get("final_keywords", [])
            if isinstance(fk, list):
                out.extend([x for x in fk if isinstance(x, str)])
    return out


def _extract_labeled_keywords(obj: Dict[str, Any]) -> List[str]:
    candidates: List[str] = []

    fk_top = obj.get("final_keywords", [])
    if isinstance(fk_top, list):
        candidates.extend([x for x in fk_top if isinstance(x, str)])

    kw = obj.get("keywords", None)
    if isinstance(kw, list):
        candidates.extend([x for x in kw if isinstance(x, str)])
    elif isinstance(kw, dict):
        fk = kw.get("final_keywords", [])
        if isinstance(fk, list):
            candidates.extend([x for x in fk if isinstance(x, str)])
        candidates.extend(_flatten_keyword_dict(kw))

    for alt_key in ["keyword_result", "keywords_pred", "keyword_pred", "predicted_keywords"]:
        alt = obj.get(alt_key, None)
        if isinstance(alt, dict):
            fk = alt.get("final_keywords", [])
            if isinstance(fk, list):
                candidates.extend([x for x in fk if isinstance(x, str)])
            candidates.extend(_flatten_keyword_dict(alt))

    cleaned = []
    seen = set()
    for x in candidates:
        x = x.strip()
        if not x or x == "None":
            continue
        if x not in seen:
            seen.add(x)
            cleaned.append(x)
    return cleaned


def compute_label_document_frequency(
    train_dir: str,
    logger: logging.Logger,
    alias_to_canonical: Optional[Dict[str, str]] = None,
) -> Dict[str, int]:
    freq: Dict[str, int] = {}
    alias_to_canonical = alias_to_canonical or {}

    if not os.path.isdir(train_dir):
        raise FileNotFoundError(f"train_dir not found: {train_dir}")

    files = [f for f in os.listdir(train_dir) if f.endswith(".json")]
    logger.info(f"📊 라벨 document frequency 계산 시작 | files={len(files)}")

    for fname in files:
        path = os.path.join(train_dir, fname)
        try:
            data = load_json(path)
        except Exception:
            continue

        kws = canonicalize_keywords(_extract_labeled_keywords(data), alias_to_canonical)
        for kw in kws:
            freq[kw] = freq.get(kw, 0) + 1

    logger.info(f"📊 라벨 DF 계산 완료 | labels={len(freq)}")
    return freq


def load_keyword_config(
    base_path: str,
    new_path: str,
    logger: logging.Logger,
    train_dir: Optional[str] = None,
    min_label_freq: int = 1,
    alias_to_canonical: Optional[Dict[str, str]] = None,
    alias_canonical_to_category: Optional[Dict[str, str]] = None,
) -> Tuple[Dict[str, List[str]], List[str], Dict[str, int], Dict[int, str], Dict[str, str], List[str]]:
    if not os.path.exists(base_path):
        raise FileNotFoundError(f"base_keywords.json not found: {base_path}")

    alias_to_canonical = alias_to_canonical or {}
    alias_canonical_to_category = alias_canonical_to_category or {}

    categories = ["menu", "taste", "texture", "topping", "store"]

    base_cfg = load_json(base_path)

    kw_by_cat: Dict[str, List[str]] = {}
    for cat in categories:
        raw_kws = base_cfg.get(cat, [])
        canon_kws = canonicalize_keywords(raw_kws, alias_to_canonical)
        kw_by_cat[cat] = canon_kws

    for canon, cat in alias_canonical_to_category.items():
        if cat in kw_by_cat and canon not in kw_by_cat[cat]:
            kw_by_cat[cat].append(canon)

    for cat in categories:
        kw_by_cat[cat] = sorted(set(kw_by_cat.get(cat, [])))

    base_all_raw = base_cfg.get("all_keywords", [])
    base_all = canonicalize_keywords(base_all_raw, alias_to_canonical)

    if os.path.exists(new_path):
        new_cfg = load_json(new_path)
        new_all_raw = new_cfg.get("all_keywords", [])
    else:
        new_all_raw = []

    new_all_canon = canonicalize_keywords(new_all_raw, alias_to_canonical)
    new_only = [k for k in new_all_canon if k not in base_all]
    all_keywords = sorted(set(base_all + new_only))

    kw2cat: Dict[str, str] = {}
    for cat, kws in kw_by_cat.items():
        for k in kws:
            kw2cat[k] = cat

    for k in all_keywords:
        if k not in kw2cat:
            kw2cat[k] = alias_canonical_to_category.get(k, "menu")

    for k in new_only:
        cat = kw2cat.get(k, alias_canonical_to_category.get(k, "menu"))
        if cat not in kw_by_cat:
            kw_by_cat[cat] = []
        if k not in kw_by_cat[cat]:
            kw_by_cat[cat].append(k)

    for cat in categories:
        kw_by_cat[cat] = sorted(set(kw_by_cat.get(cat, [])))

    if train_dir and min_label_freq > 1:
        df_map = compute_label_document_frequency(
            train_dir=train_dir,
            logger=logger,
            alias_to_canonical=alias_to_canonical,
        )

        protected_new_keywords = set(new_only)

        filtered_keywords = []
        dropped = []
        kept_by_protection = []

        for kw in all_keywords:
            freq = df_map.get(kw, 0)

            if kw in protected_new_keywords:
                filtered_keywords.append(kw)
                if freq < min_label_freq:
                    kept_by_protection.append((kw, freq))
                continue

            if freq >= min_label_freq:
                filtered_keywords.append(kw)
            else:
                dropped.append((kw, freq))

        all_keywords = sorted(set(filtered_keywords))
        kept_set = set(all_keywords)

        for cat in categories:
            kw_by_cat[cat] = [kw for kw in kw_by_cat.get(cat, []) if kw in kept_set]

        kw2cat = {kw: kw2cat.get(kw, alias_canonical_to_category.get(kw, "menu")) for kw in all_keywords}

        logger.info(f"🧹 희소 라벨 제거 | min_label_freq={min_label_freq}")
        logger.info(f"  - 남은 라벨 수: {len(all_keywords)}")
        logger.info(f"  - 제거된 라벨 수: {len(dropped)}")
        if dropped:
            logger.info(f"  - 제거 예시: {dropped[:20]}")

        logger.info(f"🆕 new_keyword 보호 유지 수: {len(kept_by_protection)}")
        if kept_by_protection:
            logger.info(f"  - 보호 유지 예시: {kept_by_protection[:20]}")

    label2id = {kw: i for i, kw in enumerate(all_keywords)}
    id2label = {i: kw for kw, i in label2id.items()}

    logger.info("------------------------------------------------------------")
    logger.info("📋 키워드 설정 요약")
    logger.info(f"  - base_all_raw (중복 포함): {len(base_all_raw)}")
    logger.info(f"  - base_all (canonical 중복 제거): {len(base_all)}")
    logger.info(f"  - new_keywords_raw: {len(new_all_raw)}")
    logger.info(f"  - new_only (canonical): {len(new_only)}")
    logger.info(f"  - 최종 라벨 수: {len(all_keywords)}")
    logger.info("------------------------------------------------------------")

    return kw_by_cat, all_keywords, label2id, id2label, kw2cat, new_only


# ============================================================
# 3. dessert_en 기반 매장 메타
# ============================================================

BEVERAGE_TOKENS = [
    "커피", "아메리카노", "라떼", "라테", "콜드브루",
    "카푸치노", "에스프레소", "음료", "차", "티",
    "에이드", "스무디", "주스"
]

DESSERT_TOKENS = [
    "빵", "디저트", "케이크", "베이커리",
    "크로와상", "크루아상", "스콘", "쿠키", "타르트",
    "마카롱", "마들렌", "휘낭시에", "까눌레", "도넛", "도너츠",
    "크로플", "브라우니", "파이", "롤케이크", "샌드위치"
]


def build_place_profile_from_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    review_keywords = meta.get("review_keywords", [])
    beverage_score = 0
    dessert_score = 0

    for item in review_keywords:
        kw_text = item.get("keyword", "")
        cnt = item.get("count", 0)
        if any(tok in kw_text for tok in BEVERAGE_TOKENS):
            beverage_score += cnt
        if any(tok in kw_text for tok in DESSERT_TOKENS):
            dessert_score += cnt

    is_beverage_shop = False
    if beverage_score >= 20 and beverage_score >= 2 * max(dessert_score, 1):
        is_beverage_shop = True

    return {
        "is_beverage_shop": is_beverage_shop,
        "menu_keywords": set(),
        "beverage_score": beverage_score,
        "dessert_score": dessert_score,
    }


def load_dessert_profiles(path: str, logger: logging.Logger) -> Dict[str, Dict[str, Any]]:
    if not os.path.exists(path):
        logger.warning(f"⚠️ dessert_en.json 없음: {path} (매장 메타 없이 진행)")
        return {}

    raw = load_json(path)
    profiles: Dict[str, Dict[str, Any]] = {}

    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        items = list(raw.values())
    else:
        items = []

    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("place_name")
        if not name:
            continue
        profiles[name] = build_place_profile_from_meta(item)

    logger.info(f"📦 dessert_en 기반 매장 메타 프로필 수: {len(profiles)}")
    return profiles


def get_place_profile(place_name: str, profiles: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    if place_name in profiles:
        return profiles[place_name]
    return {
        "is_beverage_shop": False,
        "menu_keywords": set(),
        "beverage_score": 0,
        "dessert_score": 0,
    }


# ============================================================
# 4. 규칙 기반 추출 + 부정 문맥 처리
# ============================================================

def normalize_text_for_rule(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def text_contains_keyword_surface(text: str, kw: str) -> bool:
    norm_text = normalize_text_for_rule(text)
    norm_kw = kw.replace(" ", "").lower()
    return norm_kw in norm_text if norm_kw else False


def is_negated_keyword(kw_norm: str, text_norm: str) -> bool:
    idx = 0
    while True:
        idx = text_norm.find(kw_norm, idx)
        if idx == -1:
            break

        start = max(0, idx - 8)
        end = min(len(text_norm), idx + len(kw_norm) + 8)
        window = text_norm[start:end]

        if re.search(kw_norm + r"(하지않|지않|지않고|지않았|없다|없고|없어서|없어|없음)", window):
            return True

        if re.search(r"(안|못|별로|전혀|그닥|그다지)[^가-힣0-9]*" + kw_norm, window):
            return True

        if re.search(kw_norm + r"[^가-힣0-9]*(느낌이없|느낌안나|느낌이안나)", window):
            return True

        idx += len(kw_norm)

    return False


def has_positive_occurrence(kw: str, text_norm: str) -> bool:
    kw_norm = kw.replace(" ", "").lower()
    if not kw_norm:
        return False
    if kw_norm not in text_norm:
        return False
    if is_negated_keyword(kw_norm, text_norm):
        return False
    return True


def rule_based_extract_keywords(text: str, kw_by_cat: Dict[str, List[str]]) -> Dict[str, List[str]]:
    norm = normalize_text_for_rule(text)
    hits = {"menu": [], "taste": [], "texture": [], "topping": [], "store": []}

    for cat, kw_list in kw_by_cat.items():
        for kw in kw_list:
            if has_positive_occurrence(kw, norm):
                hits[cat].append(kw)

    for cat in hits:
        hits[cat] = sorted(list(set(hits[cat])))
    return hits


# ============================================================
# 5. 학습 데이터 로딩
# ============================================================

def load_train_data_from_folder(
    train_dir: str,
    label2id: Dict[str, int],
    kw_by_cat: Dict[str, List[str]],
    place_profiles: Dict[str, Dict[str, Any]],
    logger: logging.Logger,
    debug_negation: bool = False,
    weak_label_from_store_keywords: bool = True,
    alias_to_canonical: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """
    리뷰 본문에서 직접 잡힌 rule_final을 우선 사용.
    매장 대표 keywords는 리뷰 본문에 surface evidence가 있을 때만 약하게 반영.
    """
    samples: List[Dict[str, Any]] = []
    alias_to_canonical = alias_to_canonical or {}
    if not os.path.isdir(train_dir):
        raise FileNotFoundError(f"train_dir not found: {train_dir}")

    files = [f for f in os.listdir(train_dir) if f.endswith(".json")]
    logger.info(f"📂 학습 파일 개수: {len(files)} ({train_dir})")

    neg_dbg_count = 0

    for fname in files:
        path = os.path.join(train_dir, fname)
        try:
            data = load_json(path)
        except Exception as e:
            logger.warning(f"⚠️ JSON 로드 실패: {fname} | {e}")
            continue

        place = data.get("place_name") or os.path.splitext(fname)[0]
        profile = get_place_profile(place, place_profiles)
        is_beverage_shop = profile["is_beverage_shop"]

        labeled_keywords = canonicalize_keywords(_extract_labeled_keywords(data), alias_to_canonical)
        labeled_keywords = [k for k in labeled_keywords if k in label2id]

        reviews = data.get("reviews", []) or []
        if not reviews:
            continue

        if debug_negation and labeled_keywords:
            for rv in reviews:
                txt = (rv.get("review_content") or "").strip()
                if not txt:
                    continue
                nt = normalize_text_for_rule(txt)
                for kw in labeled_keywords[: min(5, len(labeled_keywords))]:
                    kw_norm = kw.replace(" ", "").lower()
                    if kw_norm and kw_norm in nt and is_negated_keyword(kw_norm, nt):
                        logger.info(f"🧪 NEGATION_SAMPLE | place={place} | kw={kw} | text={txt[:120]}")
                        neg_dbg_count += 1
                        if neg_dbg_count >= 20:
                            break
                if neg_dbg_count >= 20:
                    break

        for rv in reviews:
            text = (rv.get("review_content") or "").strip()
            if not text:
                continue

            rule_hits = rule_based_extract_keywords(text, kw_by_cat)
            rule_final: List[str] = []
            for cat in ["menu", "taste", "texture", "topping", "store"]:
                rule_final.extend(rule_hits.get(cat, []))

            rule_final = canonicalize_keywords(rule_final, alias_to_canonical)
            merged_labels = set(rule_final)

            if weak_label_from_store_keywords:
                for kw in labeled_keywords:
                    if text_contains_keyword_surface(text, kw):
                        merged_labels.add(kw)

            merged_labels = [k for k in merged_labels if k in label2id]
            if not merged_labels:
                continue

            label_vec = np.zeros(len(label2id), dtype=np.float32)
            for k in merged_labels:
                label_vec[label2id[k]] = 1.0

            samples.append(
                {
                    "text": text,
                    "labels": label_vec,
                    "place_name": place,
                    "is_beverage_shop": is_beverage_shop,
                }
            )

    logger.info(f"✅ 생성된 학습 샘플 수: {len(samples)}")
    return samples


def predict_keywords_for_texts(
    texts: List[str],
    model: KeywordExtractorModel,
    tokenizer: AutoTokenizer,
    label_list: List[str],
    kw_by_cat: Dict[str, List[str]],
    kw2cat: Dict[str, str],
    place_profile: Optional[Dict[str, Any]] = None,
    threshold_menu: float = 0.50,
    threshold_other: float = 0.50,
    alias_to_canonical: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    alias_to_canonical = alias_to_canonical or {}

    if not texts:
        return {
            "menu_labels": [],
            "topping_labels": [],
            "taste_labels": [],
            "texture_labels": [],
            "store_labels": [],
            "final_keywords": [],
            "keyword_stats": {},
        }

    if place_profile is None:
        place_profile = {
            "is_beverage_shop": False,
            "menu_keywords": set(),
            "beverage_score": 0,
            "dessert_score": 0,
        }

    is_beverage_shop = place_profile.get("is_beverage_shop", False)

    idx_by_cat = {"menu": [], "topping": [], "taste": [], "texture": [], "store": []}
    for i, kw in enumerate(label_list):
        cat = kw2cat.get(kw, "menu")
        if cat in idx_by_cat:
            idx_by_cat[cat].append(i)

    kw_seen_in_bread_ctx: Dict[str, bool] = {kw: False for kw in label_list}
    kw_positive_counts: Dict[str, int] = {kw: 0 for kw in label_list}

    all_probs = []
    for text in texts:
        ctx = classify_review_context(text, place_profile)
        norm = normalize_text_for_rule(text)

        for kw in label_list:
            if has_positive_occurrence(kw, norm):
                kw_positive_counts[kw] += 1

        enc = tokenizer(
            text,
            padding="max_length",
            truncation=True,
            max_length=MAX_SEQ_LEN,
            return_tensors="pt",
        )

        with torch.no_grad():
            logits = model(
                input_ids=enc["input_ids"].to(DEVICE),
                attention_mask=enc["attention_mask"].to(DEVICE),
            )
            probs = torch.sigmoid(logits).cpu().numpy()[0]

        if ctx == "beverage" or (ctx == "generic" and is_beverage_shop):
            for idx in idx_by_cat["topping"]:
                probs[idx] = 0.0
            for idx in idx_by_cat["taste"]:
                probs[idx] = 0.0

        if (ctx == "bread") or (ctx == "generic" and not is_beverage_shop):
            for kw in label_list:
                kw_norm = kw.replace(" ", "").lower()
                if kw_norm and kw_norm in norm:
                    kw_seen_in_bread_ctx[kw] = True

        all_probs.append(probs)

    avg_probs = np.mean(all_probs, axis=0)
    kw_scores = {kw: avg_probs[i] for i, kw in enumerate(label_list)}

    menu_labels, topping_labels, taste_labels, texture_labels, store_labels = [], [], [], [], []

    for kw, score in kw_scores.items():
        cat = kw2cat.get(kw, "menu")
        if cat == "menu":
            if score >= threshold_menu:
                menu_labels.append(kw)
        elif cat == "topping":
            if score >= threshold_other:
                topping_labels.append(kw)
        elif cat == "taste":
            if score >= threshold_other:
                taste_labels.append(kw)
        elif cat == "texture":
            if score >= threshold_other:
                texture_labels.append(kw)
        elif cat == "store":
            if score >= 0.50:
                store_labels.append(kw)

    concat_text = "\n".join(texts)

    rb_hits = rule_based_extract_keywords(concat_text, kw_by_cat)
    for k in rb_hits.get("menu", []):
        if k not in menu_labels and k in label_list:
            menu_labels.append(k)
    for k in rb_hits.get("topping", []):
        if k not in topping_labels and k in label_list:
            topping_labels.append(k)
    for k in rb_hits.get("taste", []):
        if k not in taste_labels and k in label_list:
            taste_labels.append(k)
    for k in rb_hits.get("texture", []):
        if k not in texture_labels and k in label_list:
            texture_labels.append(k)
    for k in rb_hits.get("store", []):
        if k not in store_labels and k in label_list:
            store_labels.append(k)

    def filter_taste_topping(kws: List[str]) -> List[str]:
        kept = []
        for k in kws:
            if not kw_seen_in_bread_ctx.get(k, False):
                continue
            if kw_positive_counts.get(k, 0) <= 0:
                continue
            kept.append(k)
        return kept

    topping_labels = filter_taste_topping(topping_labels)
    taste_labels = filter_taste_topping(taste_labels)

    def filter_by_positive_count(kws: List[str]) -> List[str]:
        return [k for k in kws if kw_positive_counts.get(k, 0) > 0]

    menu_labels = filter_by_positive_count(menu_labels)
    store_labels = filter_by_positive_count(store_labels)
    texture_labels = filter_by_positive_count(texture_labels)

    if is_beverage_shop:
        filtered_menu = []
        for k in menu_labels:
            if k in INGREDIENT_LIKE_KEYWORDS and not kw_seen_in_bread_ctx.get(k, False):
                continue
            filtered_menu.append(k)
        menu_labels = filtered_menu

    menu_labels = canonicalize_keywords(menu_labels, alias_to_canonical)
    topping_labels = canonicalize_keywords(topping_labels, alias_to_canonical)
    taste_labels = canonicalize_keywords(taste_labels, alias_to_canonical)
    texture_labels = canonicalize_keywords(texture_labels, alias_to_canonical)
    store_labels = canonicalize_keywords(store_labels, alias_to_canonical)

    final_keywords = sorted(set(menu_labels + topping_labels + taste_labels + texture_labels + store_labels))

    num_reviews = len(texts)
    keyword_stats = {
        kw: {
            "pos_count": int(kw_positive_counts[kw]),
            "ratio": float(kw_positive_counts[kw] / num_reviews) if num_reviews > 0 else 0.0,
        }
        for kw in final_keywords
    }

    return {
        "menu_labels": menu_labels,
        "topping_labels": topping_labels,
        "taste_labels": taste_labels,
        "texture_labels": texture_labels,
        "store_labels": store_labels,
        "final_keywords": final_keywords,
        "keyword_stats": keyword_stats,
    }


def run_predict_folder(
    test_dir: str,
    base_kw_path: str,
    new_kw_path: str,
    dessert_meta_path: str,
    checkpoint_path: str,
    logger: logging.Logger,
    alias_to_canonical: Optional[Dict[str, str]] = None,
    alias_canonical_to_category: Optional[Dict[str, str]] = None,
):
    if not os.path.isdir(test_dir):
        raise FileNotFoundError(f"test_dir not found: {test_dir}")

    kw_by_cat, label_list_all, _, _, kw2cat, _ = load_keyword_config(
        base_kw_path,
        new_kw_path,
        logger,
        alias_to_canonical=alias_to_canonical,
        alias_canonical_to_category=alias_canonical_to_category,
    )
    profiles = load_dessert_profiles(dessert_meta_path, logger)
    model, tokenizer, label_list_ckpt, kw2cat_ckpt = load_trained_model_for_inference(checkpoint_path, logger)

    if label_list_ckpt != label_list_all:
        logger.warning("⚠️ 체크포인트 label_list와 현재 키워드 구성(label_list_all)이 다를 수 있습니다.")

    files = [f for f in os.listdir(test_dir) if f.endswith(".json")]
    logger.info(f"📂 테스트 파일 개수: {len(files)} ({test_dir})")

    for fname in files:
        path = os.path.join(test_dir, fname)
        data = load_json(path)
        place = data.get("place_name") or os.path.splitext(fname)[0]

        profile = get_place_profile(place, profiles)
        reviews = data.get("reviews", []) or []
        texts = [r.get("review_content", "") for r in reviews if r.get("review_content", "")]

        logger.info("=" * 60)
        logger.info(f"🏷  {fname} | 매장명: {place} | 리뷰 {len(texts)}개")

        kw_result = predict_keywords_for_texts(
            texts, model, tokenizer, label_list_ckpt, kw_by_cat, kw2cat_ckpt,
            place_profile=profile, alias_to_canonical=alias_to_canonical
        )

        data["keywords_pred"] = kw_result
        save_json(data, path)

        logger.info(f"  ✅ 예측 키워드: {kw_result['final_keywords']}")
        logger.info(f"  💾 저장 완료 → {path}")


# ============================================================
# 13. main
# ============================================================

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["train", "predict-folder"])

    parser.add_argument("--train_dir", type=str, default=DEFAULT_TRAIN_DIR)
    parser.add_argument("--test_dir", type=str, default=DEFAULT_TEST_DIR)

    parser.add_argument("--base_keywords", type=str, default=DEFAULT_BASE_KEYWORD_PATH)
    parser.add_argument("--new_keywords", type=str, default=DEFAULT_NEW_KEYWORD_PATH)
    parser.add_argument("--dessert_meta", type=str, default=DEFAULT_DESSERT_META_PATH)
    parser.add_argument("--alias_keywords", type=str, default=DEFAULT_ALIAS_KEYWORD_PATH)

    parser.add_argument("--checkpoint", type=str, default=DEFAULT_CHECKPOINT_PATH)
    parser.add_argument("--init_checkpoint", type=str, default=None)
    parser.add_argument("--log_file", type=str, default=None)

    parser.add_argument("--debug_negation", action="store_true")
    parser.add_argument("--suggest_trends", action="store_true")
    parser.add_argument("--trend_topk", type=int, default=30)
    parser.add_argument("--trend_min_freq", type=int, default=5)
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--per_label_topk", type=int, default=20)
    parser.add_argument("--save_metrics_json", action="store_true")

    parser.add_argument("--min_label_freq", type=int, default=3)
    parser.add_argument("--disable_weak_store_keywords", action="store_true")

    args = parser.parse_args()

    logger = setup_logger(args.log_file)
    set_seed(42)

    model_dir = os.path.dirname(os.path.abspath(__file__))

    def _abs(p: str) -> str:
        if os.path.isabs(p):
            return p
        return os.path.join(model_dir, p)

    base_kw_path = _abs(args.base_keywords)
    new_kw_path = _abs(args.new_keywords)
    dessert_meta_path = _abs(args.dessert_meta)
    alias_kw_path = _abs(args.alias_keywords)
    checkpoint_path = _abs(args.checkpoint)
    init_checkpoint_path = _abs(args.init_checkpoint) if args.init_checkpoint else None

    train_dir = _abs(args.train_dir)
    test_dir = _abs(args.test_dir)

    logger.info(f"MODE: {args.mode}")
    logger.info(f"DEVICE: {DEVICE}")
    logger.info(f"train_dir={train_dir}")
    logger.info(f"test_dir={test_dir}")
    logger.info(f"checkpoint={checkpoint_path}")
    logger.info(f"init_checkpoint={init_checkpoint_path}")
    logger.info(f"alias_keywords={alias_kw_path}")

    alias_to_canonical, alias_canonical_to_category, _, _ = load_alias_keywords(alias_kw_path, logger)

    if args.mode == "train":
        logger.info("============================================================")
        logger.info("🍞 KoELECTRA 키워드 추출 모델 학습 시작")
        logger.info("============================================================")

        kw_by_cat, label_list, label2id, _, kw2cat, new_only = load_keyword_config(
            base_kw_path,
            new_kw_path,
            logger,
            train_dir=train_dir,
            min_label_freq=args.min_label_freq,
            alias_to_canonical=alias_to_canonical,
            alias_canonical_to_category=alias_canonical_to_category,
        )

        profiles = load_dessert_profiles(dessert_meta_path, logger)

        if args.suggest_trends:
            suggest_trend_candidates(
                train_dir=train_dir,
                known_labels=set(label_list),
                logger=logger,
                topk=args.trend_topk,
                min_freq=args.trend_min_freq,
            )

        samples = load_train_data_from_folder(
            train_dir=train_dir,
            label2id=label2id,
            kw_by_cat=kw_by_cat,
            place_profiles=profiles,
            logger=logger,
            debug_negation=args.debug_negation,
            weak_label_from_store_keywords=not args.disable_weak_store_keywords,
            alias_to_canonical=alias_to_canonical,
        )

        if new_only:
            new_ids = {label2id[k] for k in new_only if k in label2id}
            if new_ids:
                cnt = 0
                for s in samples:
                    vec = s["labels"]
                    if any(vec[i] > 0 for i in new_ids):
                        cnt += 1
                logger.info(f"🆕 new_keyword 라벨 포함 샘플 비율: {cnt}/{len(samples)} ({(cnt/max(len(samples),1))*100:.1f}%)")

        train_model(
            samples=samples,
            label_list=label_list,
            kw2cat=kw2cat,
            checkpoint_path=checkpoint_path,
            logger=logger,
            threshold=args.threshold,
            per_label_topk=args.per_label_topk,
            save_metrics=args.save_metrics_json,
            init_checkpoint_path=init_checkpoint_path,
        )

    elif args.mode == "predict-folder":
        logger.info("============================================================")
        logger.info("🔎 predict-folder 실행")
        logger.info("============================================================")

        run_predict_folder(
            test_dir=test_dir,
            base_kw_path=base_kw_path,
            new_kw_path=new_kw_path,
            dessert_meta_path=dessert_meta_path,
            checkpoint_path=checkpoint_path,
            logger=logger,
            alias_to_canonical=alias_to_canonical,
            alias_canonical_to_category=alias_canonical_to_category,
        )


if __name__ == "__main__":
    main()