# -*- coding: utf-8 -*-
"""
KoELECTRA 멀티라벨 키워드 추출 모델 (자동 재학습 파이프라인용)

변경 사항
- dessert_en.json 의존 제거
- review_keywords 기반 매장 프로필 생성
- 자동 재학습 파이프라인(run_retraining.py / promote_model.py)에서 바로 사용할 수 있는
  train / predict-folder / checkpoint save-load 구조 제공
- warm-start(init_checkpoint) 지원
- checkpoint 안에 label_list / kw2cat / thresholds / metrics 저장
- Windows cp949 환경에서도 비교적 안전하게 로그가 남도록 이모지 제거
"""

from __future__ import annotations

import os
import re
import json
import math
import random
import argparse
import logging
from dataclasses import dataclass
from collections import defaultdict
from typing import List, Dict, Any, Tuple, Optional

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn
from torch.utils.data import Dataset, DataLoader, WeightedRandomSampler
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
DEFAULT_ALIAS_KEYWORD_PATH = "alias_keywords.json"

MAX_SEQ_LEN = 256
BATCH_SIZE = 16
EPOCHS = 5
BASE_LR = 1e-5
HEAD_LR = 5e-5
WEIGHT_DECAY = 0.01
GRAD_CLIP_NORM = 1.0
VAL_RATIO = 0.1
MIN_VAL_SIZE = 64
SEED = 42

USE_GROUP_SPLIT = True
USE_WEIGHTED_SAMPLER = True
SAMPLER_ALPHA = 0.5
FOCAL_GAMMA = 1.5
USE_FOCAL_LOSS = True

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

DEFAULT_THRESHOLDS_BY_CAT = {
    "menu": 0.50,
    "taste": 0.50,
    "texture": 0.50,
    "topping": 0.50,
    "store": 0.50,
}

INGREDIENT_LIKE_KEYWORDS = {
    "버터", "우유", "치즈", "초코", "초콜릿", "팥", "말차", "녹차",
    "딸기", "블루베리", "레몬", "귤", "망고", "바나나", "밤", "고구마",
    "옥수수", "감자", "꿀", "소금", "카야", "크림", "생크림", "쿠키앤크림",
}

# ============================================================
# Logging / seed / JSON utils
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


def set_seed(seed: int = SEED):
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
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ============================================================
# Keyword / alias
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
        logger.info("alias_keywords 미사용")
        return alias_to_canonical, canonical_to_category, alias_debug, canonical_to_surfaces

    if not os.path.exists(alias_path):
        logger.warning(f"alias_keywords 파일 없음: {alias_path}")
        return alias_to_canonical, canonical_to_category, alias_debug, canonical_to_surfaces

    try:
        alias_cfg = load_json_loose(alias_path)
    except Exception as e:
        logger.warning(f"alias_keywords 로드 실패: {e}")
        return alias_to_canonical, canonical_to_category, alias_debug, canonical_to_surfaces

    if not isinstance(alias_cfg, dict):
        logger.warning("alias_keywords 형식이 dict가 아닙니다.")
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
    logger.info("alias_keywords 로드 완료")
    logger.info(f"  - canonical 수: {len(canonical_to_category)}")
    logger.info(f"  - alias 포함 총 표면형 수: {len(alias_to_canonical)}")
    if dup_aliases:
        logger.warning(f"alias 충돌 수: {len(dup_aliases)}")
        logger.warning(f"alias 충돌 예시(앞 20개): {dup_aliases[:20]}")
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
    logger.info(f"라벨 document frequency 계산 시작 | files={len(files)}")

    for fname in files:
        path = os.path.join(train_dir, fname)
        try:
            data = load_json(path)
        except Exception:
            continue

        kws = canonicalize_keywords(_extract_labeled_keywords(data), alias_to_canonical)
        for kw in kws:
            freq[kw] = freq.get(kw, 0) + 1

    logger.info(f"라벨 DF 계산 완료 | labels={len(freq)}")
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
        kw_by_cat.setdefault(cat, [])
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

        logger.info(f"희소 라벨 제거 | min_label_freq={min_label_freq}")
        logger.info(f"  - 남은 라벨 수: {len(all_keywords)}")
        logger.info(f"  - 제거된 라벨 수: {len(dropped)}")
        if dropped:
            logger.info(f"  - 제거 예시: {dropped[:20]}")
        logger.info(f"new_keyword 보호 유지 수: {len(kept_by_protection)}")
        if kept_by_protection:
            logger.info(f"  - 보호 유지 예시: {kept_by_protection[:20]}")

    label2id = {kw: i for i, kw in enumerate(all_keywords)}
    id2label = {i: kw for kw, i in label2id.items()}

    logger.info("------------------------------------------------------------")
    logger.info("키워드 설정 요약")
    logger.info(f"  - base_all_raw (중복 포함): {len(base_all_raw)}")
    logger.info(f"  - base_all (canonical 중복 제거): {len(base_all)}")
    logger.info(f"  - new_keywords_raw: {len(new_all_raw)}")
    logger.info(f"  - new_only (canonical): {len(new_only)}")
    logger.info(f"  - 최종 라벨 수: {len(all_keywords)}")
    logger.info("------------------------------------------------------------")

    return kw_by_cat, all_keywords, label2id, id2label, kw2cat, new_only


# ============================================================
# 3. review_keywords 기반 매장 메타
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


def build_place_profile_from_review_keywords(review_keywords: List[Dict[str, Any]]) -> Dict[str, Any]:
    beverage_score = 0
    dessert_score = 0
    for item in review_keywords or []:
        if not isinstance(item, dict):
            continue
        kw_text = str(item.get("keyword", "")).strip()
        cnt_raw = item.get("count", 0)
        try:
            cnt = int(cnt_raw)
        except Exception:
            cnt = 0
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


# ============================================================
# 4. 규칙 기반 추출 + 문맥 처리
# ============================================================

def normalize_text_for_rule(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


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


def classify_review_context(text: str, place_profile: Optional[Dict[str, Any]] = None) -> str:
    """
    보수적인 문맥 분류.
    beverage 관련 표면형이 강하면 beverage,
    그 외는 bread.
    """
    norm = normalize_text_for_rule(text)
    bev_hits = sum(1 for tok in BEVERAGE_TOKENS if tok.replace(" ", "") in norm)
    des_hits = sum(1 for tok in DESSERT_TOKENS if tok.replace(" ", "") in norm)

    if bev_hits >= 2 and bev_hits > des_hits:
        return "beverage"
    if des_hits > 0:
        return "bread"

    if place_profile and place_profile.get("is_beverage_shop"):
        return "generic"
    return "bread"


# ============================================================
# 5. Dataset / model
# ============================================================
class KeywordReviewDataset(Dataset):
    def __init__(self, samples: List[Dict[str, Any]], tokenizer: AutoTokenizer):
        self.samples = samples
        self.tokenizer = tokenizer

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int) -> Dict[str, torch.Tensor]:
        s = self.samples[idx]
        enc = self.tokenizer(
            s["text"],
            padding="max_length",
            truncation=True,
            max_length=MAX_SEQ_LEN,
            return_tensors="pt",
        )
        return {
            "input_ids": enc["input_ids"].squeeze(0),
            "attention_mask": enc["attention_mask"].squeeze(0),
            "labels": torch.tensor(s["labels"], dtype=torch.float32),
        }


class KeywordExtractorModel(nn.Module):
    def __init__(self, num_labels: int):
        super().__init__()
        self.encoder = AutoModel.from_pretrained(BASE_MODEL_NAME)
        hidden_size = self.encoder.config.hidden_size
        self.dropout = nn.Dropout(0.2)
        self.classifier = nn.Linear(hidden_size, num_labels)

    def forward(self, input_ids, attention_mask):
        outputs = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        cls_output = outputs.last_hidden_state[:, 0]
        x = self.dropout(cls_output)
        logits = self.classifier(x)
        return logits


# ============================================================
# 6. 학습 데이터 로딩
# ============================================================

def build_label_vector_from_keywords(
    keywords: List[str],
    label2id: Dict[str, int],
    alias_to_canonical: Dict[str, str],
) -> np.ndarray:
    label_vec = np.zeros(len(label2id), dtype=np.float32)
    canon_keywords = canonicalize_keywords(keywords, alias_to_canonical)
    for kw in canon_keywords:
        if kw in label2id:
            label_vec[label2id[kw]] = 1.0
    return label_vec


def load_train_data_from_folder(
    train_dir: str,
    label2id: Dict[str, int],
    kw_by_cat: Dict[str, List[str]],
    logger: logging.Logger,
    debug_negation: bool = False,
    weak_label_from_store_keywords: bool = True,
    alias_to_canonical: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """
    자동 재학습용.
    - 매장 JSON 안의 labeled keywords를 우선 사용
    - 리뷰 단위 rule hit를 합쳐 학습 샘플 생성
    - 실제 라벨 벡터를 생성 (dummy 0-vector 금지)
    """
    samples: List[Dict[str, Any]] = []
    alias_to_canonical = alias_to_canonical or {}

    if not os.path.isdir(train_dir):
        raise FileNotFoundError(f"train_dir not found: {train_dir}")

    files = [f for f in os.listdir(train_dir) if f.endswith(".json")]
    logger.info(f"학습 파일 개수: {len(files)} ({train_dir})")

    neg_dbg_count = 0
    stores_with_new_label = 0

    all_new_labels_seen: set[str] = set()

    for fname in files:
        path = os.path.join(train_dir, fname)
        try:
            data = load_json(path)
        except Exception as e:
            logger.warning(f"JSON 로드 실패: {fname} | {e}")
            continue

        place = data.get("place_name") or os.path.splitext(fname)[0]
        review_keywords = data.get("review_keywords", []) or []
        profile = build_place_profile_from_review_keywords(review_keywords)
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
                        logger.info(f"NEGATION_SAMPLE | place={place} | kw={kw} | text={txt[:120]}")
                        neg_dbg_count += 1
                        if neg_dbg_count >= 20:
                            break
                if neg_dbg_count >= 20:
                    break

        store_has_new = False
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
                    if has_positive_occurrence(kw, normalize_text_for_rule(text)):
                        merged_labels.add(kw)

            merged_labels = [k for k in merged_labels if k in label2id]
            if not merged_labels:
                continue

            label_vec = build_label_vector_from_keywords(merged_labels, label2id, alias_to_canonical)

            if label_vec.sum() <= 0:
                continue

            all_new_labels_seen.update(merged_labels)
            store_has_new = True

            samples.append(
                {
                    "text": text,
                    "labels": label_vec,
                    "place_name": place,
                    "is_beverage_shop": is_beverage_shop,
                }
            )

        if store_has_new:
            stores_with_new_label += 1

    logger.info(f"생성된 학습 샘플 수: {len(samples)}")
    logger.info(f"라벨이 반영된 매장 수: {stores_with_new_label}")
    return samples


# ============================================================
# 7. 학습 / 평가
# ============================================================

def split_train_val(
    samples: List[Dict[str, Any]],
    val_ratio: float = VAL_RATIO,
    use_group_split: bool = USE_GROUP_SPLIT,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    if len(samples) < 10:
        return samples, []

    if not use_group_split:
        idxs = list(range(len(samples)))
        random.shuffle(idxs)
        val_size = max(int(len(samples) * val_ratio), MIN_VAL_SIZE)
        val_size = min(val_size, max(1, len(samples) // 5))
        val_idxs = set(idxs[:val_size])
        train_samples = [samples[i] for i in range(len(samples)) if i not in val_idxs]
        val_samples = [samples[i] for i in range(len(samples)) if i in val_idxs]
        return train_samples, val_samples

    group_to_samples: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for s in samples:
        group = str(s.get("place_name") or "__unknown_place__")
        group_to_samples[group].append(s)

    groups = list(group_to_samples.keys())
    random.shuffle(groups)

    total_n = len(samples)
    target_val_size = max(int(total_n * val_ratio), MIN_VAL_SIZE)
    target_val_size = min(target_val_size, max(1, total_n // 5))

    val_groups = []
    val_count = 0
    for g in groups:
        if val_count >= target_val_size:
            break
        val_groups.append(g)
        val_count += len(group_to_samples[g])

    val_group_set = set(val_groups)
    train_samples, val_samples = [], []
    for g, rows in group_to_samples.items():
        if g in val_group_set:
            val_samples.extend(rows)
        else:
            train_samples.extend(rows)

    return train_samples, val_samples


def build_pos_weight(samples: List[Dict[str, Any]], num_labels: int) -> torch.Tensor:
    y = np.stack([s["labels"] for s in samples], axis=0)
    pos = y.sum(axis=0)
    neg = len(samples) - pos
    pos_weight = (neg + 1.0) / (pos + 1.0)
    pos_weight = np.clip(pos_weight, 1.0, 20.0)
    return torch.tensor(pos_weight, dtype=torch.float32)


def build_sample_weights(samples: List[Dict[str, Any]], alpha: float = SAMPLER_ALPHA) -> torch.DoubleTensor:
    if not samples:
        return torch.DoubleTensor([])

    y = np.stack([s["labels"] for s in samples], axis=0)
    label_freq = y.sum(axis=0) + 1.0
    inv_freq = 1.0 / np.power(label_freq, alpha)

    sample_weights = []
    for s in samples:
        labels = s["labels"]
        pos_idx = np.where(labels > 0)[0]
        if len(pos_idx) == 0:
            w = 1.0
        else:
            w = float(inv_freq[pos_idx].mean())
        sample_weights.append(w)

    sample_weights = np.asarray(sample_weights, dtype=np.float64)
    sample_weights = sample_weights / sample_weights.mean()
    return torch.DoubleTensor(sample_weights)


class BCEFocalLoss(nn.Module):
    def __init__(self, pos_weight: Optional[torch.Tensor] = None, gamma: float = 1.5):
        super().__init__()
        self.pos_weight = pos_weight
        self.gamma = gamma

    def forward(self, logits: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        bce = F.binary_cross_entropy_with_logits(
            logits,
            targets,
            reduction="none",
            pos_weight=self.pos_weight,
        )
        probs = torch.sigmoid(logits)
        pt = torch.where(targets > 0.5, probs, 1.0 - probs)
        focal_term = (1.0 - pt).pow(self.gamma)
        loss = focal_term * bce
        return loss.mean()


def compute_metrics_from_logits(
    logits: np.ndarray,
    labels: np.ndarray,
    label_list: List[str],
    kw2cat: Dict[str, str],
    thresholds_by_cat: Dict[str, float],
) -> Dict[str, Any]:
    probs = 1.0 / (1.0 + np.exp(-logits))
    preds = np.zeros_like(probs, dtype=np.int32)

    for i, kw in enumerate(label_list):
        cat = kw2cat.get(kw, "menu")
        th = thresholds_by_cat.get(cat, 0.5)
        preds[:, i] = (probs[:, i] >= th).astype(np.int32)

    p_micro, r_micro, f_micro, _ = precision_recall_fscore_support(
        labels, preds, average="micro", zero_division=0
    )
    p_macro, r_macro, f_macro, _ = precision_recall_fscore_support(
        labels, preds, average="macro", zero_division=0
    )
    p_weighted, r_weighted, f_weighted, _ = precision_recall_fscore_support(
        labels, preds, average="weighted", zero_division=0
    )

    return {
        "micro_precision": float(p_micro),
        "micro_recall": float(r_micro),
        "micro_f1": float(f_micro),
        "macro_precision": float(p_macro),
        "macro_recall": float(r_macro),
        "macro_f1": float(f_macro),
        "weighted_precision": float(p_weighted),
        "weighted_recall": float(r_weighted),
        "weighted_f1": float(f_weighted),
    }


def sweep_global_threshold(
    logits: np.ndarray,
    labels: np.ndarray,
    label_list: List[str],
    kw2cat: Dict[str, str],
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    search_space = np.arange(0.30, 0.71, 0.05)
    cats = list(DEFAULT_THRESHOLDS_BY_CAT.keys())

    best_thresholds = {cat: 0.5 for cat in cats}
    best_metrics = compute_metrics_from_logits(logits, labels, label_list, kw2cat, best_thresholds)

    for cat in cats:
        best_cat_th = best_thresholds[cat]
        best_cat_score = best_metrics["macro_f1"]

        for th in search_space:
            candidate = dict(best_thresholds)
            candidate[cat] = float(th)
            metrics = compute_metrics_from_logits(logits, labels, label_list, kw2cat, candidate)
            if metrics["macro_f1"] > best_cat_score:
                best_cat_score = metrics["macro_f1"]
                best_cat_th = float(th)
                best_metrics = metrics

        best_thresholds[cat] = best_cat_th

    return best_thresholds, best_metrics


def save_checkpoint(
    path: str,
    model: KeywordExtractorModel,
    label_list: List[str],
    kw2cat: Dict[str, str],
    thresholds_by_cat: Dict[str, float],
    metrics: Dict[str, Any],
):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    payload = {
        "state_dict": model.state_dict(),
        "base_model_name": BASE_MODEL_NAME,
        "label_list": label_list,
        "kw2cat": kw2cat,
        "thresholds_by_cat": thresholds_by_cat,
        "metrics": metrics,
        "max_seq_len": MAX_SEQ_LEN,
    }
    torch.save(payload, path)


def load_trained_model_for_inference(checkpoint_path: str, logger: logging.Logger):
    if not os.path.exists(checkpoint_path):
        raise FileNotFoundError(f"checkpoint not found: {checkpoint_path}")

    ckpt = torch.load(checkpoint_path, map_location=DEVICE)
    if isinstance(ckpt, dict) and "state_dict" in ckpt:
        label_list = ckpt["label_list"]
        kw2cat = ckpt["kw2cat"]
        model = KeywordExtractorModel(num_labels=len(label_list)).to(DEVICE)
        model.load_state_dict(ckpt["state_dict"])
        tokenizer = AutoTokenizer.from_pretrained(ckpt.get("base_model_name", BASE_MODEL_NAME))
        model.eval()

        logger.info("torch.cuda.is_available()=%s", torch.cuda.is_available())
        logger.info("torch.cuda.device_count()=%s", torch.cuda.device_count())
        if torch.cuda.is_available():
            logger.info("cuda.current_device()=%s", torch.cuda.current_device())
            logger.info("cuda.device_name=%s", torch.cuda.get_device_name(torch.cuda.current_device()))
        logger.info("DEVICE const=%s", DEVICE)
        logger.info("model device=%s", next(model.parameters()).device)

        return model, tokenizer, label_list, kw2cat

    raise RuntimeError("지원하지 않는 checkpoint 형식입니다")

def train_model(
    samples: List[Dict[str, Any]],
    label_list: List[str],
    kw2cat: Dict[str, str],
    checkpoint_path: str,
    logger: logging.Logger,
    threshold: float = 0.5,
    per_label_topk: int = 20,
    save_metrics: bool = False,
    init_checkpoint_path: Optional[str] = None,
):
    del threshold, per_label_topk  # 현재 자동 sweep 사용

    if not samples:
        raise ValueError("학습 샘플이 없습니다")

    logger.info(f"train samples: {len(samples)}")
    logger.info(f"num_labels: {len(label_list)}")

    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL_NAME)
    train_samples, val_samples = split_train_val(samples)
    logger.info(
        "split -> train=%d | val=%d | unique_train_places=%d | unique_val_places=%d",
        len(train_samples),
        len(val_samples),
        len({s.get("place_name") for s in train_samples}),
        len({s.get("place_name") for s in val_samples}),
    )

    train_dataset = KeywordReviewDataset(train_samples, tokenizer)
    if USE_WEIGHTED_SAMPLER:
        sample_weights = build_sample_weights(train_samples, alpha=SAMPLER_ALPHA)
        sampler = WeightedRandomSampler(
            weights=sample_weights,
            num_samples=len(sample_weights),
            replacement=True,
        )
        train_loader = DataLoader(train_dataset, batch_size=BATCH_SIZE, sampler=sampler)
        logger.info("WeightedRandomSampler 적용 | alpha=%.2f", SAMPLER_ALPHA)
    else:
        train_loader = DataLoader(train_dataset, batch_size=BATCH_SIZE, shuffle=True)

    val_loader = None
    if val_samples:
        val_dataset = KeywordReviewDataset(val_samples, tokenizer)
        val_loader = DataLoader(val_dataset, batch_size=BATCH_SIZE, shuffle=False)

    model = KeywordExtractorModel(num_labels=len(label_list)).to(DEVICE)

    if init_checkpoint_path and os.path.exists(init_checkpoint_path):
        logger.info(f"warm-start checkpoint 로드: {init_checkpoint_path}")
        init_ckpt = torch.load(init_checkpoint_path, map_location=DEVICE)
        state_dict = init_ckpt["state_dict"] if isinstance(init_ckpt, dict) and "state_dict" in init_ckpt else init_ckpt
        missing, unexpected = model.load_state_dict(state_dict, strict=False)
        logger.info(f"warm-start missing={len(missing)} | unexpected={len(unexpected)}")

    encoder_params = []
    head_params = []
    for name, p in model.named_parameters():
        if not p.requires_grad:
            continue
        if name.startswith("encoder"):
            encoder_params.append(p)
        else:
            head_params.append(p)

    optimizer = torch.optim.AdamW(
        [
            {"params": encoder_params, "lr": BASE_LR, "weight_decay": WEIGHT_DECAY},
            {"params": head_params, "lr": HEAD_LR, "weight_decay": WEIGHT_DECAY},
        ]
    )

    pos_weight = build_pos_weight(train_samples, len(label_list)).to(DEVICE)
    if USE_FOCAL_LOSS:
        criterion = BCEFocalLoss(pos_weight=pos_weight, gamma=FOCAL_GAMMA)
        logger.info("Focal BCE 사용 | gamma=%.2f", FOCAL_GAMMA)
    else:
        criterion = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
        logger.info("기본 BCEWithLogitsLoss 사용")

    best_state = None
    best_metric = -1.0
    best_metrics = {}
    best_thresholds = DEFAULT_THRESHOLDS_BY_CAT.copy()

    for epoch in range(EPOCHS):
        model.train()
        total_loss = 0.0
        for batch in train_loader:
            input_ids = batch["input_ids"].to(DEVICE)
            attention_mask = batch["attention_mask"].to(DEVICE)
            labels = batch["labels"].to(DEVICE)

            logits = model(input_ids, attention_mask)
            loss = criterion(logits, labels)

            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), GRAD_CLIP_NORM)
            optimizer.step()

            total_loss += loss.item()

        avg_loss = total_loss / max(len(train_loader), 1)
        logger.info(f"Epoch {epoch+1}/{EPOCHS} | train_loss={avg_loss:.4f}")

        if val_loader is not None:
            model.eval()
            val_logits = []
            val_labels = []
            with torch.no_grad():
                for batch in val_loader:
                    input_ids = batch["input_ids"].to(DEVICE)
                    attention_mask = batch["attention_mask"].to(DEVICE)
                    labels = batch["labels"].cpu().numpy()
                    logits = model(input_ids, attention_mask).cpu().numpy()
                    val_logits.append(logits)
                    val_labels.append(labels)

            val_logits_np = np.concatenate(val_logits, axis=0)
            val_labels_np = np.concatenate(val_labels, axis=0)
            thresholds_by_cat, metrics = sweep_global_threshold(val_logits_np, val_labels_np, label_list, kw2cat)
            logger.info(
                "val metrics | macro_f1=%.4f micro_f1=%.4f thresholds=%s",
                metrics.get("macro_f1", 0.0),
                metrics.get("micro_f1", 0.0),
                thresholds_by_cat,
            )

            score = metrics.get("macro_f1", 0.0)
            if score > best_metric:
                best_metric = score
                best_state = {k: v.detach().cpu() for k, v in model.state_dict().items()}
                best_metrics = metrics
                best_thresholds = thresholds_by_cat
        else:
            # validation이 없으면 마지막 epoch 기준 저장
            best_state = {k: v.detach().cpu() for k, v in model.state_dict().items()}
            best_metrics = {"macro_f1": None, "micro_f1": None}
            best_thresholds = DEFAULT_THRESHOLDS_BY_CAT.copy()

    if best_state is None:
        raise RuntimeError("best_state 생성 실패")

    model.load_state_dict(best_state)
    save_checkpoint(
        path=checkpoint_path,
        model=model,
        label_list=label_list,
        kw2cat=kw2cat,
        thresholds_by_cat=best_thresholds,
        metrics=best_metrics,
    )
    logger.info(f"모델 저장 완료: {checkpoint_path}")

    if save_metrics:
        metrics_path = os.path.splitext(checkpoint_path)[0] + ".metrics.json"
        save_json(
            {
                "checkpoint_path": checkpoint_path,
                "label_count": len(label_list),
                "thresholds_by_cat": best_thresholds,
                "metrics": best_metrics,
            },
            metrics_path,
        )
        logger.info(f"metrics 저장 완료: {metrics_path}")


# ============================================================
# 8. 추론
# ============================================================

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

    model.eval()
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


# ============================================================
# 9. predict-folder
# ============================================================

def run_predict_folder(
    test_dir: str,
    base_kw_path: str,
    new_kw_path: str,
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
    
    model, tokenizer, label_list_ckpt, kw2cat_ckpt = load_trained_model_for_inference(checkpoint_path, logger)

    if label_list_ckpt != label_list_all:
        logger.warning("체크포인트 label_list와 현재 키워드 구성(label_list_all)이 다를 수 있습니다.")

    files = [f for f in os.listdir(test_dir) if f.endswith(".json")]
    logger.info(f"테스트 파일 개수: {len(files)} ({test_dir})")

    for fname in files:
        path = os.path.join(test_dir, fname)
        data = load_json(path)
        place = data.get("place_name") or os.path.splitext(fname)[0]

        review_keywords = data.get("review_keywords", []) or []
        profile = build_place_profile_from_review_keywords(review_keywords)

        reviews = data.get("reviews", []) or []
        texts = [r.get("review_content", "") for r in reviews if r.get("review_content", "")]

        logger.info("=" * 60)
        logger.info(f"{fname} | 매장명: {place} | 리뷰 {len(texts)}개")

        kw_result = predict_keywords_for_texts(
            texts,
            model,
            tokenizer,
            label_list_ckpt,
            kw_by_cat,
            kw2cat_ckpt,
            place_profile=profile,
            alias_to_canonical=alias_to_canonical,
        )

        data["keywords_pred"] = kw_result
        save_json(data, path)
        logger.info(f"예측 키워드: {kw_result['final_keywords']}")
        logger.info(f"저장 완료 -> {path}")


# ============================================================
# 10. trend helper (옵션)
# ============================================================

def suggest_trend_candidates(
    train_dir: str,
    known_labels: set[str],
    logger: logging.Logger,
    topk: int = 30,
    min_freq: int = 5,
):
    if not os.path.isdir(train_dir):
        return

    counter: Dict[str, int] = {}
    files = [f for f in os.listdir(train_dir) if f.endswith(".json")]
    for fname in files:
        path = os.path.join(train_dir, fname)
        try:
            data = load_json(path)
        except Exception:
            continue
        reviews = data.get("reviews", []) or []
        for rv in reviews:
            text = normalize_text_for_rule(rv.get("review_content", ""))
            for tok in re.findall(r"[가-힣a-zA-Z]{2,}", text):
                if tok in known_labels:
                    continue
                counter[tok] = counter.get(tok, 0) + 1

    cands = sorted([(k, v) for k, v in counter.items() if v >= min_freq], key=lambda x: (-x[1], x[0]))[:topk]
    if cands:
        logger.info(f"trend candidate 예시: {cands[:20]}")


# ============================================================
# 11. main
# ============================================================

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["train", "predict-folder"])

    parser.add_argument("--train_dir", type=str, default=DEFAULT_TRAIN_DIR)
    parser.add_argument("--test_dir", type=str, default=DEFAULT_TEST_DIR)

    parser.add_argument("--base_keywords", type=str, default=DEFAULT_BASE_KEYWORD_PATH)
    parser.add_argument("--new_keywords", type=str, default=DEFAULT_NEW_KEYWORD_PATH)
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
    parser.add_argument("--disable_group_split", action="store_true")
    parser.add_argument("--disable_weighted_sampler", action="store_true")
    parser.add_argument("--sampler_alpha", type=float, default=0.5)
    parser.add_argument("--disable_focal_loss", action="store_true")
    parser.add_argument("--focal_gamma", type=float, default=1.5)

    args = parser.parse_args()

    global USE_GROUP_SPLIT, USE_WEIGHTED_SAMPLER, SAMPLER_ALPHA, USE_FOCAL_LOSS, FOCAL_GAMMA

    logger = setup_logger(args.log_file)
    set_seed(SEED)

    USE_GROUP_SPLIT = not args.disable_group_split
    USE_WEIGHTED_SAMPLER = not args.disable_weighted_sampler
    SAMPLER_ALPHA = args.sampler_alpha
    USE_FOCAL_LOSS = not args.disable_focal_loss
    FOCAL_GAMMA = args.focal_gamma

    model_dir = os.path.dirname(os.path.abspath(__file__))

    def _abs(p: str) -> str:
        if os.path.isabs(p):
            return p
        return os.path.join(model_dir, p)

    base_kw_path = _abs(args.base_keywords)
    new_kw_path = _abs(args.new_keywords)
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
        logger.info("KoELECTRA 키워드 추출 모델 학습 시작")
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
                logger.info(f"new_keyword 라벨 포함 샘플 비율: {cnt}/{len(samples)} ({(cnt/max(len(samples),1))*100:.1f}%)")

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
        logger.info("predict-folder 실행")
        logger.info("============================================================")
        run_predict_folder(
            test_dir=test_dir,
            base_kw_path=base_kw_path,
            new_kw_path=new_kw_path,
            checkpoint_path=checkpoint_path,
            logger=logger,
            alias_to_canonical=alias_to_canonical,
            alias_canonical_to_category=alias_canonical_to_category,
        )


if __name__ == "__main__":
    main()
