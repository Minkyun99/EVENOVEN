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
        raw = f.read()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        cleaned = re.sub(r",\s*([}\]])", r"\1", raw)
        return json.loads(cleaned)


def save_json(data: Any, path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ============================================================
# 2. 키워드 설정
# ============================================================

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
    """
    train json의 다양한 정답 키워드 구조를 허용해서 추출한다.

    지원 구조:
    1) top-level final_keywords
    2) keywords 가 list
    3) keywords.final_keywords
    4) keywords 가 category dict (menu/taste/texture/topping/store)
    5) keyword_result.final_keywords / keywords_pred.final_keywords 등 대체 필드
    """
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

    cleaned: List[str] = []
    seen = set()
    for x in candidates:
        x = x.strip()
        if not x or x in seen:
            continue
        seen.add(x)
        cleaned.append(x)
    return cleaned


def normalize_text_key(s: str) -> str:
    if not isinstance(s, str):
        return ""
    s = s.strip().lower()
    s = re.sub(r"\s+", "", s)
    return s


def load_alias_keywords(
    alias_path: Optional[str],
    logger: logging.Logger,
) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, List[str]]]:
    alias_to_canonical: Dict[str, str] = {}
    canonical_to_category: Dict[str, str] = {}
    canonical_to_aliases: Dict[str, List[str]] = {}

    if not alias_path:
        logger.info("ℹ️ alias_keywords 미사용")
        return alias_to_canonical, canonical_to_category, canonical_to_aliases

    if not os.path.exists(alias_path):
        logger.warning(f"⚠️ alias_keywords 파일 없음: {alias_path}")
        return alias_to_canonical, canonical_to_category, canonical_to_aliases

    try:
        alias_cfg = load_json_loose(alias_path)
    except Exception as e:
        logger.warning(f"⚠️ alias_keywords 로드 실패: {alias_path} | {e}")
        return alias_to_canonical, canonical_to_category, canonical_to_aliases

    if not isinstance(alias_cfg, dict):
        logger.warning("⚠️ alias_keywords 형식이 dict가 아닙니다.")
        return alias_to_canonical, canonical_to_category, canonical_to_aliases

    conflict_logs = []

    for cat, mapping in alias_cfg.items():
        if not isinstance(mapping, dict):
            continue

        for canonical, aliases in mapping.items():
            if not isinstance(canonical, str):
                continue

            canonical = canonical.strip()
            canonical_norm = normalize_text_key(canonical)
            if not canonical_norm:
                continue

            canonical_to_category[canonical] = cat
            if canonical not in canonical_to_aliases:
                canonical_to_aliases[canonical] = [canonical]

            prev = alias_to_canonical.get(canonical_norm)
            if prev is None:
                alias_to_canonical[canonical_norm] = canonical
            elif prev != canonical:
                conflict_logs.append((canonical, canonical, prev))

            if not isinstance(aliases, list):
                continue

            for alias in aliases:
                if not isinstance(alias, str):
                    continue
                alias = alias.strip()
                alias_norm = normalize_text_key(alias)
                if not alias_norm:
                    continue

                prev = alias_to_canonical.get(alias_norm)
                if prev is None:
                    alias_to_canonical[alias_norm] = canonical
                    if alias not in canonical_to_aliases[canonical]:
                        canonical_to_aliases[canonical].append(alias)
                elif prev == canonical:
                    if alias not in canonical_to_aliases[canonical]:
                        canonical_to_aliases[canonical].append(alias)
                else:
                    conflict_logs.append((alias, canonical, prev))

    logger.info("============================================================")
    logger.info("🧩 alias_keywords 로드 완료")
    logger.info(f"  - canonical 수: {len(canonical_to_category)}")
    logger.info(f"  - alias 포함 총 표면형 수: {len(alias_to_canonical)}")
    if conflict_logs:
        logger.warning(f"⚠️ alias 충돌 수: {len(conflict_logs)}")
        logger.warning(f"⚠️ alias 충돌 예시(앞 20개): {conflict_logs[:20]}")
    logger.info("============================================================")

    return alias_to_canonical, canonical_to_category, canonical_to_aliases


def canonicalize_keyword(kw: str, alias_to_canonical: Optional[Dict[str, str]] = None) -> str:
    alias_to_canonical = alias_to_canonical or {}
    if not isinstance(kw, str):
        return ""
    kw = kw.strip()
    if not kw:
        return ""
    return alias_to_canonical.get(normalize_text_key(kw), kw)


def canonicalize_keywords(
    keywords: List[str],
    alias_to_canonical: Optional[Dict[str, str]] = None,
) -> List[str]:
    alias_to_canonical = alias_to_canonical or {}
    out = []
    for kw in keywords:
        canon = canonicalize_keyword(kw, alias_to_canonical)
        if canon:
            out.append(canon)
    return sorted(set(out))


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
    """
    base_keywords.json + new_keyword.json 을 합쳐 최종 라벨 리스트/매핑 생성.
    alias_keywords.json 이 있으면 alias를 canonical로 통합.
    필요 시 train_dir 기준 document frequency로 희소 라벨 제거.
    """
    if not os.path.exists(base_path):
        raise FileNotFoundError(f"base_keywords.json not found: {base_path}")

    alias_to_canonical = alias_to_canonical or {}
    alias_canonical_to_category = alias_canonical_to_category or {}

    base_cfg = load_json(base_path)
    categories = ["menu", "taste", "texture", "topping", "store"]

    kw_by_cat: Dict[str, List[str]] = {}
    for cat in categories:
        raw = base_cfg.get(cat, [])
        if not isinstance(raw, list):
            raw = []
        kw_by_cat[cat] = canonicalize_keywords(raw, alias_to_canonical)

    for canon, cat in alias_canonical_to_category.items():
        if cat in kw_by_cat and canon not in kw_by_cat[cat]:
            kw_by_cat[cat].append(canon)

    for cat in categories:
        kw_by_cat[cat] = sorted(set(kw_by_cat[cat]))

    base_all_raw = base_cfg.get("all_keywords", [])
    if not isinstance(base_all_raw, list):
        base_all_raw = []
    base_all = canonicalize_keywords(base_all_raw, alias_to_canonical)

    if os.path.exists(new_path):
        new_cfg = load_json(new_path)
        new_all_raw = new_cfg.get("all_keywords", [])
        if not isinstance(new_all_raw, list):
            new_all_raw = []
    else:
        new_all_raw = []

    new_all_canon = canonicalize_keywords(new_all_raw, alias_to_canonical)
    new_only = sorted([k for k in new_all_canon if k not in base_all])
    all_keywords = sorted(set(base_all + new_only))

    kw2cat: Dict[str, str] = {}
    for cat, kws in kw_by_cat.items():
        for k in kws:
            kw2cat[k] = cat

    for k in all_keywords:
        if k not in kw2cat:
            kw2cat[k] = alias_canonical_to_category.get(k, "menu")

    if train_dir and min_label_freq > 1:
        df_map = compute_label_document_frequency(
            train_dir=train_dir,
            logger=logger,
            alias_to_canonical=alias_to_canonical,
        )
        filtered_keywords = []
        dropped = []

        for kw in all_keywords:
            freq = df_map.get(kw, 0)
            if freq >= min_label_freq:
                filtered_keywords.append(kw)
            else:
                dropped.append((kw, freq))

        all_keywords = filtered_keywords
        kept_set = set(all_keywords)
        for cat in categories:
            kw_by_cat[cat] = [kw for kw in kw_by_cat[cat] if kw in kept_set]

        logger.info(f"🧹 희소 라벨 제거 | min_label_freq={min_label_freq}")
        logger.info(f"  - 남은 라벨 수: {len(all_keywords)}")
        logger.info(f"  - 제거된 라벨 수: {len(dropped)}")
        if dropped:
            logger.info(f"  - 제거 예시: {dropped[:20]}")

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


def get_keyword_surfaces(
    kw: str,
    canonical_to_aliases: Optional[Dict[str, List[str]]] = None,
) -> List[str]:
    canonical_to_aliases = canonical_to_aliases or {}
    surfaces = canonical_to_aliases.get(kw, [kw])
    return [s for s in surfaces if isinstance(s, str) and s.strip()]


def text_contains_keyword_surface(
    text: str,
    kw: str,
    canonical_to_aliases: Optional[Dict[str, List[str]]] = None,
) -> bool:
    norm_text = normalize_text_for_rule(text)
    for surface in get_keyword_surfaces(kw, canonical_to_aliases):
        norm_kw = normalize_text_key(surface)
        if norm_kw and norm_kw in norm_text:
            return True
    return False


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


def has_positive_occurrence(
    kw: str,
    text_norm: str,
    canonical_to_aliases: Optional[Dict[str, List[str]]] = None,
) -> bool:
    for surface in get_keyword_surfaces(kw, canonical_to_aliases):
        kw_norm = normalize_text_key(surface)
        if not kw_norm:
            continue
        if kw_norm not in text_norm:
            continue
        if is_negated_keyword(kw_norm, text_norm):
            continue
        return True
    return False


def rule_based_extract_keywords(
    text: str,
    kw_by_cat: Dict[str, List[str]],
    canonical_to_aliases: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, List[str]]:
    norm = normalize_text_for_rule(text)
    hits = {"menu": [], "taste": [], "texture": [], "topping": [], "store": []}

    for cat, kw_list in kw_by_cat.items():
        for kw in kw_list:
            if has_positive_occurrence(kw, norm, canonical_to_aliases):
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
    canonical_to_aliases: Optional[Dict[str, List[str]]] = None,
) -> List[Dict[str, Any]]:
    """
    리뷰 본문에서 직접 잡힌 rule_final을 우선 사용.
    매장 대표 keywords는 리뷰 본문에 surface evidence가 있을 때만 약하게 반영.
    alias_keywords가 있으면 학습 라벨과 리뷰 표면형을 canonical 기준으로 통합.
    """
    samples: List[Dict[str, Any]] = []
    alias_to_canonical = alias_to_canonical or {}
    canonical_to_aliases = canonical_to_aliases or {}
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

        labeled_keywords = _extract_labeled_keywords(data)
        labeled_keywords = canonicalize_keywords(labeled_keywords, alias_to_canonical)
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
                    for surface in get_keyword_surfaces(kw, canonical_to_aliases):
                        kw_norm = normalize_text_key(surface)
                        if kw_norm and kw_norm in nt and is_negated_keyword(kw_norm, nt):
                            logger.info(
                                f"🧪 NEGATION_SAMPLE | place={place} | kw={kw} | surface={surface} | text={txt[:120]}"
                            )
                            neg_dbg_count += 1
                            break
                    if neg_dbg_count >= 20:
                        break
                if neg_dbg_count >= 20:
                    break

        for rv in reviews:
            text = (rv.get("review_content") or "").strip()
            if not text:
                continue

            rule_hits = rule_based_extract_keywords(text, kw_by_cat, canonical_to_aliases)
            rule_final: List[str] = []
            for cat in ["menu", "taste", "texture", "topping", "store"]:
                rule_final.extend(rule_hits.get(cat, []))
            rule_final = canonicalize_keywords(rule_final, alias_to_canonical)

            merged_labels = set(rule_final)

            if weak_label_from_store_keywords:
                for kw in labeled_keywords:
                    if text_contains_keyword_surface(text, kw, canonical_to_aliases):
                        merged_labels.add(kw)

            merged_labels = sorted(k for k in merged_labels if k in label2id)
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


# ============================================================
# 6. Dataset / Dataloader
# ============================================================

class ReviewDataset(Dataset):
    def __init__(self, samples: List[Dict[str, Any]], tokenizer: AutoTokenizer, max_len: int):
        self.samples = samples
        self.tokenizer = tokenizer
        self.max_len = max_len

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx: int):
        item = self.samples[idx]
        text = item["text"]
        labels = item["labels"]

        enc = self.tokenizer(
            text,
            padding="max_length",
            truncation=True,
            max_length=self.max_len,
            return_tensors="pt",
        )

        return {
            "input_ids": enc["input_ids"].squeeze(0),
            "attention_mask": enc["attention_mask"].squeeze(0),
            "labels": torch.tensor(labels, dtype=torch.float32),
        }


def create_dataloader(dataset: Dataset, batch_size: int, shuffle: bool) -> DataLoader:
    return DataLoader(dataset, batch_size=batch_size, shuffle=shuffle, num_workers=0)


# ============================================================
# 7. 모델 정의
# ============================================================

class KeywordExtractorModel(nn.Module):
    def __init__(self, num_labels: int):
        super().__init__()
        self.encoder = AutoModel.from_pretrained(BASE_MODEL_NAME)
        hidden_size = self.encoder.config.hidden_size
        self.classifier = nn.Linear(hidden_size, num_labels)

    def forward(self, input_ids, attention_mask):
        outputs = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        pooled = outputs.last_hidden_state[:, 0, :]
        logits = self.classifier(pooled)
        return logits


# ============================================================
# 7-1. checkpoint warm-start 유틸
# ============================================================

def load_checkpoint_safely(
    checkpoint_path: str,
    map_location: torch.device,
    logger: logging.Logger,
) -> Optional[Dict[str, Any]]:
    if not checkpoint_path or not os.path.exists(checkpoint_path):
        logger.warning(f"⚠️ 체크포인트 없음: {checkpoint_path}")
        return None

    logger.info(f"📦 체크포인트 로드 시작: {checkpoint_path}")
    ckpt = torch.load(checkpoint_path, map_location=map_location)
    logger.info("📦 체크포인트 로드 완료")

    if not isinstance(ckpt, dict):
        logger.warning("⚠️ 체크포인트 형식이 dict가 아닙니다.")
        return None

    logger.info(f"📦 checkpoint keys: {list(ckpt.keys())}")
    return ckpt


def load_pretrained_keyword_checkpoint(
    model: nn.Module,
    checkpoint_path: str,
    current_label_list: List[str],
    logger: logging.Logger,
    device: torch.device,
) -> Tuple[nn.Module, Dict[str, Any]]:
    """
    기존 checkpoint를 현재 모델에 부분 로드.
    - encoder는 shape가 맞는 것 최대한 로드
    - classifier는 label 이름이 겹치는 row만 복사
    - 신규 라벨 row는 랜덤 초기화 유지
    """
    ckpt = load_checkpoint_safely(checkpoint_path, device, logger)
    if ckpt is None:
        logger.info("ℹ️ init_checkpoint 없이 BASE_MODEL에서 시작합니다.")
        return model, {
            "loaded": False,
            "matched_labels": 0,
            "new_labels": len(current_label_list),
            "old_labels": 0,
        }

    old_state = ckpt.get("model_state_dict", {})
    old_label_list = ckpt.get("label_list", [])

    if not old_state:
        logger.warning("⚠️ checkpoint에 model_state_dict가 없습니다.")
        return model, {
            "loaded": False,
            "matched_labels": 0,
            "new_labels": len(current_label_list),
            "old_labels": len(old_label_list),
        }

    current_state = model.state_dict()

    loaded_encoder_keys = []
    skipped_keys = []

    for k, v in old_state.items():
        if k.startswith("classifier."):
            continue
        if k in current_state and current_state[k].shape == v.shape:
            current_state[k] = v
            loaded_encoder_keys.append(k)
        else:
            skipped_keys.append(k)

    matched_labels = 0
    old_label2id = {kw: i for i, kw in enumerate(old_label_list)}
    current_label2id = {kw: i for i, kw in enumerate(current_label_list)}

    cls_w_key = "classifier.weight"
    cls_b_key = "classifier.bias"

    if cls_w_key in old_state and cls_b_key in old_state:
        old_w = old_state[cls_w_key]
        old_b = old_state[cls_b_key]

        new_w = current_state[cls_w_key]
        new_b = current_state[cls_b_key]

        for kw in current_label_list:
            if kw in old_label2id:
                old_idx = old_label2id[kw]
                new_idx = current_label2id[kw]

                if old_idx < old_w.size(0) and new_idx < new_w.size(0):
                    new_w[new_idx] = old_w[old_idx]
                    new_b[new_idx] = old_b[old_idx]
                    matched_labels += 1

        current_state[cls_w_key] = new_w
        current_state[cls_b_key] = new_b
    else:
        logger.warning("⚠️ checkpoint에 classifier.weight / classifier.bias가 없습니다.")

    model.load_state_dict(current_state, strict=False)

    new_only_labels = [kw for kw in current_label_list if kw not in old_label2id]
    old_only_labels = [kw for kw in old_label_list if kw not in current_label2id]

    logger.info("============================================================")
    logger.info("🔁 기존 checkpoint 이식 결과")
    logger.info(f"  - old labels: {len(old_label_list)}")
    logger.info(f"  - current labels: {len(current_label_list)}")
    logger.info(f"  - matched labels: {matched_labels}")
    logger.info(f"  - new-only labels: {len(new_only_labels)}")
    logger.info(f"  - old-only labels: {len(old_only_labels)}")
    logger.info(f"  - loaded encoder keys: {len(loaded_encoder_keys)}")
    if new_only_labels:
        logger.info(f"  - new-only label 예시: {new_only_labels[:20]}")
    if old_only_labels:
        logger.info(f"  - old-only label 예시: {old_only_labels[:20]}")
    if skipped_keys:
        logger.info(f"  - skipped encoder key 예시: {skipped_keys[:10]}")
    logger.info("============================================================")

    return model, {
        "loaded": True,
        "matched_labels": matched_labels,
        "new_labels": len(new_only_labels),
        "old_labels": len(old_label_list),
        "new_only_labels": new_only_labels,
        "old_only_labels": old_only_labels,
    }


# ============================================================
# 8. class imbalance
# ============================================================

def compute_pos_weight(samples: List[Dict[str, Any]], num_labels: int, logger: logging.Logger) -> torch.Tensor:
    label_sum = np.zeros(num_labels, dtype=np.float64)
    for s in samples:
        label_sum += s["labels"]

    n_samples = len(samples)
    pos = label_sum
    neg = n_samples - pos

    pos = np.clip(pos, 1.0, None)
    neg = np.clip(neg, 1.0, None)

    pos_weight = neg / pos
    pos_weight = np.clip(pos_weight, 1.0, 5.0)

    logger.info("📊 pos_weight 통계")
    logger.info(f"  - min: {pos_weight.min():.3f}")
    logger.info(f"  - max: {pos_weight.max():.3f}")
    logger.info(f"  - mean: {pos_weight.mean():.3f}")
    return torch.tensor(pos_weight, dtype=torch.float32)


def build_label_loss_weights(label_list: List[str], kw2cat: Dict[str, str], logger: logging.Logger) -> torch.Tensor:
    w = np.ones(len(label_list), dtype=np.float32)
    for i, kw in enumerate(label_list):
        cat = kw2cat.get(kw, "menu")
        if cat in ["taste", "texture", "topping"]:
            w[i] = 1.5
        elif cat == "store":
            w[i] = 1.2
        else:
            w[i] = 1.0
    logger.info("📊 카테고리별 label_loss_weights 설정 완료")
    return torch.tensor(w, dtype=torch.float32)


# ============================================================
# 9. metrics
# ============================================================

def evaluate_per_label_metrics(
    model: nn.Module,
    data_loader: DataLoader,
    label_list: List[str],
    device: torch.device,
    threshold: float = 0.5,
    topk: int = 20,
) -> Dict[str, Any]:
    model.eval()
    all_true = []
    all_pred = []

    with torch.no_grad():
        for batch in data_loader:
            input_ids = batch["input_ids"].to(device)
            attention_mask = batch["attention_mask"].to(device)
            labels = batch["labels"].to(device)

            logits = model(input_ids, attention_mask)
            probs = torch.sigmoid(logits)
            preds = (probs >= threshold).float()

            all_true.append(np.asarray(labels.cpu().tolist(), dtype=np.float32))
            all_pred.append(np.asarray(preds.cpu().tolist(), dtype=np.float32))

    y_true = np.concatenate(all_true, axis=0)
    y_pred = np.concatenate(all_pred, axis=0)

    p, r, f1, support = precision_recall_fscore_support(
        y_true, y_pred, average=None, zero_division=0
    )

    p_micro, r_micro, f1_micro, _ = precision_recall_fscore_support(
        y_true, y_pred, average="micro", zero_division=0
    )
    p_macro, r_macro, f1_macro, _ = precision_recall_fscore_support(
        y_true, y_pred, average="macro", zero_division=0
    )

    rows = []
    for i, kw in enumerate(label_list):
        rows.append(
            {
                "label": kw,
                "precision": float(p[i]),
                "recall": float(r[i]),
                "f1": float(f1[i]),
                "support": int(support[i]),
            }
        )

    by_f1_asc = sorted(rows, key=lambda x: (x["f1"], x["support"]))
    by_f1_desc = sorted(rows, key=lambda x: (-x["f1"], -x["support"]))
    by_support_desc = sorted(rows, key=lambda x: -x["support"])

    return {
        "threshold": threshold,
        "micro": {"precision": float(p_micro), "recall": float(r_micro), "f1": float(f1_micro)},
        "macro": {"precision": float(p_macro), "recall": float(r_macro), "f1": float(f1_macro)},
        "rows": rows,
        "top_f1": by_f1_desc[:topk],
        "bottom_f1": by_f1_asc[:topk],
        "top_support": by_support_desc[:topk],
    }


def evaluate_per_label_metrics_with_thresholds(
    model: nn.Module,
    data_loader: DataLoader,
    label_list: List[str],
    kw2cat: Dict[str, str],
    device: torch.device,
    thresholds: Dict[str, float],
    topk: int = 20,
) -> Dict[str, Any]:
    model.eval()
    all_true = []
    all_pred = []

    with torch.no_grad():
        for batch in data_loader:
            input_ids = batch["input_ids"].to(device)
            attention_mask = batch["attention_mask"].to(device)
            labels = batch["labels"].to(device)

            logits = model(input_ids, attention_mask)
            probs = torch.sigmoid(logits)

            preds = torch.zeros_like(probs)
            for i, kw in enumerate(label_list):
                cat = kw2cat.get(kw, "menu")
                thr = thresholds.get(cat, 0.5)
                preds[:, i] = (probs[:, i] >= thr).float()

            all_true.append(np.asarray(labels.cpu().tolist(), dtype=np.float32))
            all_pred.append(np.asarray(preds.cpu().tolist(), dtype=np.float32))

    y_true = np.concatenate(all_true, axis=0)
    y_pred = np.concatenate(all_pred, axis=0)

    p, r, f1, support = precision_recall_fscore_support(
        y_true, y_pred, average=None, zero_division=0
    )

    p_micro, r_micro, f1_micro, _ = precision_recall_fscore_support(
        y_true, y_pred, average="micro", zero_division=0
    )
    p_macro, r_macro, f1_macro, _ = precision_recall_fscore_support(
        y_true, y_pred, average="macro", zero_division=0
    )

    rows = []
    for i, kw in enumerate(label_list):
        rows.append(
            {
                "label": kw,
                "category": kw2cat.get(kw, "menu"),
                "precision": float(p[i]),
                "recall": float(r[i]),
                "f1": float(f1[i]),
                "support": int(support[i]),
            }
        )

    by_f1_asc = sorted(rows, key=lambda x: (x["f1"], x["support"]))
    by_f1_desc = sorted(rows, key=lambda x: (-x["f1"], -x["support"]))
    by_support_desc = sorted(rows, key=lambda x: -x["support"])

    return {
        "thresholds": thresholds,
        "micro": {"precision": float(p_micro), "recall": float(r_micro), "f1": float(f1_micro)},
        "macro": {"precision": float(p_macro), "recall": float(r_macro), "f1": float(f1_macro)},
        "rows": rows,
        "top_f1": by_f1_desc[:topk],
        "bottom_f1": by_f1_asc[:topk],
        "top_support": by_support_desc[:topk],
    }


def print_metrics_report(logger: logging.Logger, report: Dict[str, Any], title: str):
    micro = report["micro"]
    macro = report["macro"]

    logger.info("=" * 80)
    logger.info(f"📌 {title}")
    if "threshold" in report:
        logger.info(f"threshold={report['threshold']:.2f}")
    if "thresholds" in report:
        logger.info(f"thresholds={report['thresholds']}")
    logger.info(f"MICRO  P/R/F1 = {micro['precision']:.4f} / {micro['recall']:.4f} / {micro['f1']:.4f}")
    logger.info(f"MACRO  P/R/F1 = {macro['precision']:.4f} / {macro['recall']:.4f} / {macro['f1']:.4f}")

    logger.info("✅ TOP F1 (상위)")
    for x in report["top_f1"]:
        logger.info(
            f"  - {x['label']:<20}  F1={x['f1']:.3f}  P={x['precision']:.3f}  R={x['recall']:.3f}  sup={x['support']}"
        )

    logger.info("⚠️ BOTTOM F1 (하위, 개선 우선)")
    for x in report["bottom_f1"]:
        logger.info(
            f"  - {x['label']:<20}  F1={x['f1']:.3f}  P={x['precision']:.3f}  R={x['recall']:.3f}  sup={x['support']}"
        )

    logger.info("📊 TOP SUPPORT (등장 많은 라벨)")
    for x in report["top_support"]:
        logger.info(f"  - {x['label']:<20}  sup={x['support']}  F1={x['f1']:.3f}")
    logger.info("=" * 80)


def save_metrics_json(report: Dict[str, Any], path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)


def sweep_global_thresholds(
    model: nn.Module,
    val_loader: DataLoader,
    label_list: List[str],
    device: torch.device,
    logger: logging.Logger,
    candidates: List[float] = [0.30, 0.35, 0.40, 0.45, 0.50],
) -> List[Dict[str, Any]]:
    results = []
    logger.info("🔎 threshold sweep 시작")
    for thr in candidates:
        report = evaluate_per_label_metrics(
            model=model,
            data_loader=val_loader,
            label_list=label_list,
            device=device,
            threshold=thr,
            topk=10,
        )
        row = {
            "threshold": thr,
            "micro_f1": report["micro"]["f1"],
            "macro_f1": report["macro"]["f1"],
        }
        results.append(row)
        logger.info(
            f"  - threshold={thr:.2f} | micro_f1={row['micro_f1']:.4f} | macro_f1={row['macro_f1']:.4f}"
        )
    return results


def collect_val_predictions(
    model: nn.Module,
    data_loader: DataLoader,
    label_list: List[str],
    kw2cat: Dict[str, str],
    device: torch.device,
) -> Dict[str, Any]:
    model.eval()

    all_probs = []
    all_true = []

    with torch.no_grad():
        for batch in data_loader:
            input_ids = batch["input_ids"].to(device)
            attention_mask = batch["attention_mask"].to(device)
            labels = batch["labels"].to(device)

            logits = model(input_ids, attention_mask)
            probs = torch.sigmoid(logits)

            all_probs.append(np.asarray(probs.cpu().tolist(), dtype=np.float32))
            all_true.append(np.asarray(labels.cpu().tolist(), dtype=np.float32))

    y_prob = np.concatenate(all_probs, axis=0)
    y_true = np.concatenate(all_true, axis=0)

    cat_to_indices = {"menu": [], "taste": [], "texture": [], "topping": [], "store": []}
    for i, kw in enumerate(label_list):
        cat = kw2cat.get(kw, "menu")
        if cat in cat_to_indices:
            cat_to_indices[cat].append(i)

    return {
        "y_prob": y_prob,
        "y_true": y_true,
        "cat_to_indices": cat_to_indices,
    }


def tune_category_thresholds(
    model: nn.Module,
    data_loader: DataLoader,
    label_list: List[str],
    kw2cat: Dict[str, str],
    device: torch.device,
    logger: logging.Logger,
    candidates: List[float] = [0.35, 0.40, 0.45, 0.50, 0.55],
) -> Dict[str, float]:
    """
    카테고리별 threshold를 validation 기준으로 탐색.
    기준: 각 카테고리 내 micro F1 최대화
    """
    collected = collect_val_predictions(
        model=model,
        data_loader=data_loader,
        label_list=label_list,
        kw2cat=kw2cat,
        device=device,
    )

    y_prob = collected["y_prob"]
    y_true = collected["y_true"]
    cat_to_indices = collected["cat_to_indices"]

    best_thresholds = {}

    logger.info("🎯 category별 threshold tuning 시작")

    for cat, indices in cat_to_indices.items():
        if not indices:
            continue

        cat_true = y_true[:, indices]
        cat_prob = y_prob[:, indices]

        best_thr = 0.50
        best_f1 = -1.0

        for thr in candidates:
            cat_pred = (cat_prob >= thr).astype(np.float32)

            p, r, f1, _ = precision_recall_fscore_support(
                cat_true,
                cat_pred,
                average="micro",
                zero_division=0,
            )

            if f1 > best_f1:
                best_f1 = f1
                best_thr = thr

        best_thresholds[cat] = best_thr
        logger.info(f"  - {cat}: best_threshold={best_thr:.2f}, micro_f1={best_f1:.4f}")

    logger.info(f"🎯 최종 tuned thresholds: {best_thresholds}")
    return best_thresholds


# ============================================================
# 10. 트렌드 후보 제안
# ============================================================

def _clean_review_kw(s: str) -> str:
    s = s.strip()
    s = s.strip('"').strip("'")
    s = s.replace("\\", "")
    return s.strip()


def suggest_trend_candidates(
    train_dir: str,
    known_labels: set,
    logger: logging.Logger,
    topk: int = 30,
    min_freq: int = 5,
) -> List[Tuple[str, int]]:
    if not os.path.isdir(train_dir):
        return []

    files = [f for f in os.listdir(train_dir) if f.endswith(".json")]
    freq: Dict[str, int] = {}

    for fname in files:
        path = os.path.join(train_dir, fname)
        try:
            data = load_json(path)
        except Exception:
            continue

        rks = data.get("review_keywords", []) or []
        seen_in_place = set()
        for item in rks:
            kw = _clean_review_kw(str(item.get("keyword", "")))
            if not kw:
                continue
            if kw in known_labels:
                continue
            if len(kw) >= 25:
                continue
            seen_in_place.add(kw)

        for kw in seen_in_place:
            freq[kw] = freq.get(kw, 0) + 1

    cands = [(k, v) for k, v in freq.items() if v >= min_freq]
    cands.sort(key=lambda x: -x[1])

    logger.info("🔥 Trend 후보 키워드(리뷰 요약 키워드 기반) 제안")
    for kw, v in cands[:topk]:
        logger.info(f"  - {kw}  (places={v})")

    return cands[:topk]


# ============================================================
# 11. 학습 루프
# ============================================================

def train_model(
    samples: List[Dict[str, Any]],
    label_list: List[str],
    kw2cat: Dict[str, str],
    checkpoint_path: str,
    logger: logging.Logger,
    threshold: float = 0.5,
    per_label_topk: int = 20,
    save_metrics: bool = True,
    init_checkpoint_path: Optional[str] = None,
):
    if not samples:
        raise ValueError("학습 샘플이 없습니다. train 폴더/키워드 구성을 확인하세요.")

    logger.info("🧩 Tokenizer 로딩 시작")
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL_NAME)
    logger.info("🧩 Tokenizer 로딩 완료")

    idx = list(range(len(samples)))
    random.shuffle(idx)
    split = int(len(idx) * 0.8)
    train_idx, val_idx = idx[:split], idx[split:]
    train_samples = [samples[i] for i in train_idx]
    val_samples = [samples[i] for i in val_idx]

    train_dataset = ReviewDataset(train_samples, tokenizer, MAX_SEQ_LEN)
    val_dataset = ReviewDataset(val_samples, tokenizer, MAX_SEQ_LEN)

    train_loader = create_dataloader(train_dataset, BATCH_SIZE, True)
    val_loader = create_dataloader(val_dataset, BATCH_SIZE, False)

    logger.info("🧠 Model 로딩 시작")
    model = KeywordExtractorModel(num_labels=len(label_list)).to(DEVICE)
    logger.info("🧠 Model 로딩 완료")

    if init_checkpoint_path:
        model, init_info = load_pretrained_keyword_checkpoint(
            model=model,
            checkpoint_path=init_checkpoint_path,
            current_label_list=label_list,
            logger=logger,
            device=DEVICE,
        )
    else:
        logger.info("ℹ️ init_checkpoint_path 미사용: BASE_MODEL에서 바로 학습")

    pos_weight = compute_pos_weight(train_samples, len(label_list), logger).to(DEVICE)
    label_loss_weights = build_label_loss_weights(label_list, kw2cat, logger).to(DEVICE)

    no_decay = ["bias", "LayerNorm.weight"]
    encoder_params, classifier_params = [], []

    for name, param in model.named_parameters():
        if "classifier" in name:
            classifier_params.append((name, param))
        else:
            encoder_params.append((name, param))

    optimizer_grouped_parameters = [
        {
            "params": [p for n, p in encoder_params if not any(nd in n for nd in no_decay)],
            "weight_decay": 0.01,
            "lr": BASE_LR,
        },
        {
            "params": [p for n, p in encoder_params if any(nd in n for nd in no_decay)],
            "weight_decay": 0.0,
            "lr": BASE_LR,
        },
        {
            "params": [p for n, p in classifier_params if not any(nd in n for nd in no_decay)],
            "weight_decay": 0.01,
            "lr": HEAD_LR,
        },
        {
            "params": [p for n, p in classifier_params if any(nd in n for nd in no_decay)],
            "weight_decay": 0.0,
            "lr": HEAD_LR,
        },
    ]
    optimizer = torch.optim.AdamW(optimizer_grouped_parameters)

    def bce_weighted(logits, labels):
        loss_per_label = F.binary_cross_entropy_with_logits(
            logits,
            labels,
            pos_weight=pos_weight,
            reduction="none",
        )
        loss_per_label = loss_per_label * label_loss_weights
        return loss_per_label.mean()

    best_val = float("inf")

    logger.info(f"DEVICE: {DEVICE}")
    logger.info(f"Train samples={len(train_samples)} | Val samples={len(val_samples)}")
    logger.info(f"BASE_LR={BASE_LR} | HEAD_LR={HEAD_LR} | EPOCHS={EPOCHS}")
    logger.info("============================================================")
    logger.info("🚀 Train start")
    logger.info("============================================================")

    for epoch in range(1, EPOCHS + 1):
        model.train()
        tr_loss, tr_steps = 0.0, 0

        for batch in train_loader:
            optimizer.zero_grad()
            input_ids = batch["input_ids"].to(DEVICE)
            attention_mask = batch["attention_mask"].to(DEVICE)
            labels = batch["labels"].to(DEVICE)

            logits = model(input_ids, attention_mask)
            loss = bce_weighted(logits, labels)

            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()

            tr_loss += loss.item()
            tr_steps += 1

        tr_loss = tr_loss / max(tr_steps, 1)

        model.eval()
        val_loss, val_steps = 0.0, 0
        with torch.no_grad():
            for batch in val_loader:
                input_ids = batch["input_ids"].to(DEVICE)
                attention_mask = batch["attention_mask"].to(DEVICE)
                labels = batch["labels"].to(DEVICE)

                logits = model(input_ids, attention_mask)
                loss = bce_weighted(logits, labels)

                val_loss += loss.item()
                val_steps += 1

        val_loss = val_loss / max(val_steps, 1)

        logger.info(f"[Epoch {epoch}/{EPOCHS}] train_loss={tr_loss:.4f} | val_loss={val_loss:.4f}")

        if val_loss < best_val:
            best_val = val_loss
            logger.info(f"✅ best 갱신: val_loss={best_val:.4f}")

            torch.save(
                {
                    "model_state_dict": model.state_dict(),
                    "label_list": label_list,
                    "kw2cat": kw2cat,
                    "config": {
                        "BASE_MODEL_NAME": BASE_MODEL_NAME,
                        "MAX_SEQ_LEN": MAX_SEQ_LEN,
                    },
                },
                checkpoint_path,
            )
            logger.info(f"✅ 모델 저장 완료 → {checkpoint_path}")

    sweep_results = sweep_global_thresholds(
        model=model,
        val_loader=val_loader,
        label_list=label_list,
        device=DEVICE,
        logger=logger,
        candidates=[0.30, 0.35, 0.40, 0.45, 0.50, 0.55],
    )

    best_global_row = max(sweep_results, key=lambda x: x["micro_f1"])
    best_global_thr = best_global_row["threshold"]
    logger.info(f"🏆 best global threshold={best_global_thr:.2f} | micro_f1={best_global_row['micro_f1']:.4f}")

    initial_thresholds = {
        "menu": best_global_thr,
        "taste": best_global_thr,
        "texture": best_global_thr,
        "topping": best_global_thr,
        "store": best_global_thr,
    }
    logger.info(f"📌 initial category thresholds from global best: {initial_thresholds}")

    tuned_thresholds = tune_category_thresholds(
        model=model,
        data_loader=val_loader,
        label_list=label_list,
        kw2cat=kw2cat,
        device=DEVICE,
        logger=logger,
        candidates=[0.35, 0.40, 0.45, 0.50, 0.55],
    )

    logger.info("📈 per-label metric 계산 시작 (tuned category threshold)")
    report = evaluate_per_label_metrics_with_thresholds(
        model=model,
        data_loader=val_loader,
        label_list=label_list,
        kw2cat=kw2cat,
        device=DEVICE,
        thresholds=tuned_thresholds,
        topk=per_label_topk,
    )
    print_metrics_report(logger, report, title="VAL per-label Precision/Recall/F1 (tuned thresholds)")

    if save_metrics:
        out_json = os.path.splitext(checkpoint_path)[0] + ".val_metrics_tuned_thresholds.json"
        save_metrics_json(report, out_json)
        logger.info(f"💾 per-label metrics 저장 → {out_json}")

    return model, tokenizer, report


# ============================================================
# 12. 추론
# ============================================================

BREAD_WORDS = [
    "빵", "크로와상", "크루아상", "도넛", "도너츠",
    "꽈배기", "크로플", "스콘", "타르트", "마카롱",
    "마들렌", "휘낭시에", "까눌레", "베이글",
    "케이크", "롤케이크", "브라우니", "파이",
    "식빵", "바게트", "호밀빵", "쿠키",
]

INGREDIENT_LIKE_KEYWORDS = {
    "고구마", "단호박", "밤", "피칸", "피스타치오", "헤이즐넛",
    "딸기", "망고", "레몬", "귤", "자몽", "오렌지", "포도",
    "블루베리", "체리", "무화과", "바나나",
}


def classify_review_context(text: str, place_profile: Dict[str, Any]) -> str:
    norm = normalize_text_for_rule(text)
    has_bread = any(w in norm for w in BREAD_WORDS)
    has_bev = any(w in norm for w in BEVERAGE_TOKENS)
    if has_bread:
        return "bread"
    if has_bev:
        return "beverage"
    return "generic"


def load_trained_model_for_inference(checkpoint_path: str, logger: logging.Logger):
    if not os.path.exists(checkpoint_path):
        raise FileNotFoundError(f"체크포인트 파일을 찾을 수 없습니다: {checkpoint_path}")

    ckpt = torch.load(checkpoint_path, map_location=DEVICE)
    label_list = ckpt["label_list"]
    kw2cat = ckpt["kw2cat"]
    cfg = ckpt["config"]

    model = KeywordExtractorModel(num_labels=len(label_list))
    model.load_state_dict(ckpt["model_state_dict"])
    model.to(DEVICE)
    model.eval()

    tokenizer = AutoTokenizer.from_pretrained(cfg["BASE_MODEL_NAME"])
    logger.info(f"✅ 모델 로드 완료: {checkpoint_path} | labels={len(label_list)}")
    return model, tokenizer, label_list, kw2cat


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
    canonical_to_aliases: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, Any]:
    alias_to_canonical = alias_to_canonical or {}
    canonical_to_aliases = canonical_to_aliases or {}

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
            if has_positive_occurrence(kw, norm, canonical_to_aliases):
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
                if text_contains_keyword_surface(text, kw, canonical_to_aliases):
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

    rb_hits = rule_based_extract_keywords(concat_text, kw_by_cat, canonical_to_aliases)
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
            "pos_count": int(kw_positive_counts.get(kw, 0)),
            "ratio": float(kw_positive_counts.get(kw, 0) / num_reviews) if num_reviews > 0 else 0.0,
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
    alias_kw_path: Optional[str],
    checkpoint_path: str,
    logger: logging.Logger,
):
    if not os.path.isdir(test_dir):
        raise FileNotFoundError(f"test_dir not found: {test_dir}")

    alias_to_canonical, alias_canonical_to_category, canonical_to_aliases = load_alias_keywords(alias_kw_path, logger)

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
            texts,
            model,
            tokenizer,
            label_list_ckpt,
            kw_by_cat,
            kw2cat_ckpt,
            place_profile=profile,
            alias_to_canonical=alias_to_canonical,
            canonical_to_aliases=canonical_to_aliases,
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
    alias_kw_path = _abs(args.alias_keywords) if args.alias_keywords else None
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

    if args.mode == "train":
        logger.info("============================================================")
        logger.info("🍞 KoELECTRA 키워드 추출 모델 학습 시작")
        logger.info("============================================================")

        alias_to_canonical, alias_canonical_to_category, canonical_to_aliases = load_alias_keywords(
            alias_kw_path, logger
        )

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
            canonical_to_aliases=canonical_to_aliases,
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
            alias_kw_path=alias_kw_path,
            checkpoint_path=checkpoint_path,
            logger=logger,
        )


if __name__ == "__main__":
    main()