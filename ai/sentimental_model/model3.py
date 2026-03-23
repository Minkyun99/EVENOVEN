# -*- coding: utf-8 -*-
"""
KR-ELECTRA 기반 리뷰 평점 회귀 + 저평점 이진 보조헤드 모델 (최종본)

입력
- jsonl 파일
- text field: review_content
- label field: score 또는 score_original

핵심 아이디어
- 메인 태스크: 1~5 평점 회귀
- 보조 태스크: 저평점(기본 1~2점) 여부 이진 분류
- 목적: 저평점 표현을 backbone이 더 명확히 학습하도록 유도

기능
- train: 학습
- predict: 단건 추론
- 저장/로드 포함
- 0.5 단위 서비스 점수 반환
- safetensors 저장 오류 회피
- prediction / label shape 방어 포함
- label_ids 사용 제거 (valid_rows/test_rows 원본 사용)

실행 예시
1) 학습
python model3.py --mode train --data_path ./kakao_reviews.jsonl --model_name snunlp/KR-ELECTRA-discriminator --output_dir ./outputs/kr_electra_rating_v3 --epochs 5 --batch_size 16 --max_length 256 --lr 2e-5 --reset_output_dir

2) 추론
python model3.py --mode predict --model_dir ./outputs/kr_electra_rating_v3/best_model --predict_text "빵이 너무 퍽퍽하고 가격도 비싸서 다시는 안 갈 것 같아요."
"""

import os
import re
import json
import math
import random
import shutil
import inspect
import argparse
from dataclasses import dataclass
from typing import Dict, List, Any

import numpy as np
import torch
import torch.nn as nn

from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    accuracy_score,
    f1_score,
    cohen_kappa_score,
    precision_recall_fscore_support,
    roc_auc_score,
)

from datasets import Dataset
from transformers import (
    AutoTokenizer,
    AutoModel,
    Trainer,
    TrainingArguments,
)


# =========================================================
# 기본 유틸
# =========================================================
def seed_everything(seed: int = 42):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def ensure_dir(path: str):
    os.makedirs(path, exist_ok=True)


def save_json(path: str, data: Any):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def normalize_korean_review(text: str) -> str:
    """
    감정 신호를 최대한 유지하면서 과도한 반복만 축약
    """
    text = str(text).strip()
    text = text.replace("\n", " ")
    text = re.sub(r"\s+", " ", text)

    text = re.sub(r"(ㅋ)\1{3,}", r"ㅋㅋㅋ", text)
    text = re.sub(r"(ㅎ)\1{3,}", r"ㅎㅎㅎ", text)
    text = re.sub(r"(ㅠ)\1{3,}", r"ㅠㅠㅠ", text)
    text = re.sub(r"(!)\1{3,}", r"!!!", text)
    text = re.sub(r"(\?)\1{3,}", r"???", text)
    text = re.sub(r"(\.)\1{3,}", r"...", text)

    return text.strip()


def clip_score(x: float, lo: float = 0.0, hi: float = 5.0) -> float:
    return max(lo, min(hi, x))


def round_to_half(x: float) -> float:
    return round(x * 2.0) / 2.0


def regression_to_service_score(x: float, lo: float = 0.5, hi: float = 5.0) -> float:
    x = clip_score(float(x), lo=lo, hi=hi)
    return round_to_half(x)


def regression_to_class_1to5(x: float) -> int:
    x = clip_score(float(x), 1.0, 5.0)
    return int(round(x))


def stratify_label(score: float) -> int:
    return int(round(float(score)))


def make_low_score_label(score: float, threshold: float = 2.0) -> int:
    """
    threshold 이하를 저평점으로 간주
    예) threshold=2.0 이면 1점/2점 => 1, 나머지 => 0
    """
    return 1 if float(score) <= threshold else 0


# =========================================================
# shape 방어 유틸
# =========================================================
def unpack_prediction_output(predictions) -> np.ndarray:
    """
    Trainer.predict()/evaluate() 결과를 안전하게 logits ndarray로 변환
    """
    if isinstance(predictions, np.ndarray):
        return predictions

    if isinstance(predictions, (list, tuple)):
        first = predictions[0]
        while isinstance(first, (list, tuple)):
            first = first[0]
        return np.asarray(first)

    return np.asarray(predictions)


def ensure_1d_labels(labels) -> np.ndarray:
    """
    label_ids 또는 labels를 항상 (N,) 형태로 강제 변환
    """
    arr = np.asarray(labels)
    if arr.ndim == 0:
        arr = arr.reshape(1)
    else:
        arr = arr.reshape(-1)
    return arr.astype(np.float32)


def ensure_2col_predictions(preds) -> np.ndarray:
    """
    predictions를 항상 해석 가능한 2차원 형태로 정리
    - scalar      -> (1, 1)
    - (N,)        -> (N, 1)
    - (N, C)      -> 그대로 유지
    """
    arr = np.asarray(preds)

    if arr.ndim == 0:
        arr = arr.reshape(1, 1)
    elif arr.ndim == 1:
        arr = arr.reshape(-1, 1)

    return arr.astype(np.float32)


# =========================================================
# 데이터 로드
# =========================================================
def load_jsonl(path: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    with open(path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue

            try:
                obj = json.loads(line)
            except Exception:
                continue

            text = obj.get("review_content", None)

            score = obj.get("score", None)
            if score is None:
                score = obj.get("score_original", None)

            if text is None or score is None:
                continue

            text = normalize_korean_review(text)
            if not text:
                continue

            try:
                score = float(score)
            except Exception:
                continue

            rows.append(
                {
                    "text": text,
                    "label": score,
                    "place_name": obj.get("place_name", ""),
                    "bakery_id": obj.get("bakery_id", ""),
                }
            )

    return rows


def summarize_score_distribution(rows: List[Dict[str, Any]]) -> Dict[float, int]:
    dist: Dict[float, int] = {}
    for row in rows:
        y = float(row["label"])
        dist[y] = dist.get(y, 0) + 1
    return dict(sorted(dist.items(), key=lambda x: x[0]))


# =========================================================
# 샘플 가중치
# =========================================================
def build_regression_weight_map(
    train_rows: List[Dict[str, Any]],
    inv_freq_power: float = 0.35,
    low_score_boost_map: Dict[float, float] | None = None,
    max_weight: float = 3.0,
) -> Dict[float, float]:
    """
    회귀 loss용 가중치
    - model2보다 덜 공격적으로 설계
    - 3점은 기본값에 가깝게 둠
    """
    if low_score_boost_map is None:
        low_score_boost_map = {
            1.0: 2.0,
            2.0: 1.5,
            3.0: 1.0,
            4.0: 1.0,
            5.0: 0.9,
        }

    counts: Dict[float, int] = {}
    for row in train_rows:
        y = float(row["label"])
        counts[y] = counts.get(y, 0) + 1

    total = sum(counts.values())
    raw_weights: Dict[float, float] = {}

    for label, cnt in counts.items():
        inv_freq = (total / cnt) ** inv_freq_power
        boost = low_score_boost_map.get(label, 1.0)
        raw = inv_freq * boost
        raw_weights[label] = min(raw, max_weight)

    mean_w = sum(raw_weights.values()) / len(raw_weights)
    norm_weights = {k: v / mean_w for k, v in raw_weights.items()}

    return dict(sorted(norm_weights.items(), key=lambda x: x[0]))


def attach_training_fields(
    rows: List[Dict[str, Any]],
    reg_weight_map: Dict[float, float],
    low_score_threshold: float,
):
    out = []
    for row in rows:
        r = dict(row)
        label = float(r["label"])
        r["sample_weight"] = float(reg_weight_map.get(label, 1.0))
        r["low_score_label"] = int(make_low_score_label(label, threshold=low_score_threshold))
        out.append(r)
    return out


def compute_low_score_pos_weight(train_rows: List[Dict[str, Any]], low_score_threshold: float) -> float:
    """
    BCEWithLogitsLoss의 pos_weight 계산
    pos_weight = negative / positive
    """
    positives = 0
    negatives = 0

    for row in train_rows:
        y = make_low_score_label(float(row["label"]), threshold=low_score_threshold)
        if y == 1:
            positives += 1
        else:
            negatives += 1

    if positives == 0:
        return 1.0

    return float(negatives / positives)


# =========================================================
# 메트릭
# =========================================================
def compute_regression_metrics(
    y_true: np.ndarray,
    y_pred_raw: np.ndarray,
    service_lo: float = 0.5,
    service_hi: float = 5.0,
) -> Dict[str, float]:
    y_true = ensure_1d_labels(y_true)
    y_pred_raw = np.asarray(y_pred_raw, dtype=np.float32)

    if y_pred_raw.ndim == 0:
        y_pred_raw = y_pred_raw.reshape(1)
    else:
        y_pred_raw = y_pred_raw.reshape(-1)

    n = min(len(y_true), len(y_pred_raw))
    y_true = y_true[:n]
    y_pred_raw = y_pred_raw[:n]

    valid_mask = np.isfinite(y_true) & np.isfinite(y_pred_raw)
    y_true = y_true[valid_mask]
    y_pred_raw = y_pred_raw[valid_mask]

    if len(y_true) == 0:
        return {
            "mae": float("nan"),
            "rmse": float("nan"),
            "acc_exact_1to5": float("nan"),
            "macro_f1_1to5": float("nan"),
            "qwk_1to5": float("nan"),
            "within_0.5": float("nan"),
            "within_1.0": float("nan"),
        }

    y_pred_clip = np.array([clip_score(float(x), 0.0, 5.0) for x in y_pred_raw], dtype=np.float32)
    y_pred_service = np.array(
        [regression_to_service_score(float(x), lo=service_lo, hi=service_hi) for x in y_pred_clip],
        dtype=np.float32,
    )

    y_pred_cls = np.array([int(round(float(x))) for x in np.clip(y_pred_clip, 1.0, 5.0)], dtype=np.int64)
    y_true_cls = np.array([int(round(float(x))) for x in np.clip(y_true, 1.0, 5.0)], dtype=np.int64)

    mae = mean_absolute_error(y_true, y_pred_clip)
    rmse = math.sqrt(mean_squared_error(y_true, y_pred_clip))
    acc_exact = accuracy_score(y_true_cls, y_pred_cls)
    macro_f1 = f1_score(y_true_cls, y_pred_cls, average="macro")
    qwk = cohen_kappa_score(y_true_cls, y_pred_cls, weights="quadratic")
    within_05 = float(np.mean(np.abs(y_true - y_pred_service) <= 0.5))
    within_10 = float(np.mean(np.abs(y_true - y_pred_service) <= 1.0))

    return {
        "mae": float(mae),
        "rmse": float(rmse),
        "acc_exact_1to5": float(acc_exact),
        "macro_f1_1to5": float(macro_f1),
        "qwk_1to5": float(qwk),
        "within_0.5": float(within_05),
        "within_1.0": float(within_10),
    }


def compute_binary_metrics(
    y_true_bin: np.ndarray,
    low_score_logits: np.ndarray,
) -> Dict[str, float]:
    y_true_bin = np.asarray(y_true_bin, dtype=np.int64)
    if y_true_bin.ndim == 0:
        y_true_bin = y_true_bin.reshape(1)
    else:
        y_true_bin = y_true_bin.reshape(-1)

    low_score_logits = np.asarray(low_score_logits, dtype=np.float32)
    if low_score_logits.ndim == 0:
        low_score_logits = low_score_logits.reshape(1)
    else:
        low_score_logits = low_score_logits.reshape(-1)

    n = min(len(y_true_bin), len(low_score_logits))
    y_true_bin = y_true_bin[:n]
    low_score_logits = low_score_logits[:n]

    valid_mask = np.isfinite(low_score_logits)
    y_true_bin = y_true_bin[valid_mask]
    low_score_logits = low_score_logits[valid_mask]

    if len(y_true_bin) == 0:
        return {
            "low_score_acc": float("nan"),
            "low_score_precision": float("nan"),
            "low_score_recall": float("nan"),
            "low_score_f1": float("nan"),
            "low_score_positive_rate": float("nan"),
        }

    probs = 1.0 / (1.0 + np.exp(-low_score_logits))
    preds = (probs >= 0.5).astype(np.int64)

    acc = accuracy_score(y_true_bin, preds)
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true_bin,
        preds,
        average="binary",
        zero_division=0,
    )

    metrics = {
        "low_score_acc": float(acc),
        "low_score_precision": float(precision),
        "low_score_recall": float(recall),
        "low_score_f1": float(f1),
        "low_score_positive_rate": float(np.mean(preds)),
    }

    if len(np.unique(y_true_bin)) >= 2:
        try:
            metrics["low_score_auc"] = float(roc_auc_score(y_true_bin, probs))
        except Exception:
            pass

    return metrics


def compute_metrics(eval_pred):
    preds, labels = eval_pred

    preds = ensure_2col_predictions(unpack_prediction_output(preds))
    labels = ensure_1d_labels(labels)

    if preds.shape[1] == 1:
        reg_preds = preds[:, 0]
        low_logits = np.zeros_like(reg_preds)
    else:
        reg_preds = preds[:, 0]
        low_logits = preds[:, 1]

    y_true_bin = np.array(
        [make_low_score_label(float(x), threshold=2.0) for x in labels],
        dtype=np.int64,
    )

    metrics = {}
    metrics.update(compute_regression_metrics(labels, reg_preds))
    metrics.update(compute_binary_metrics(y_true_bin, low_logits))
    return metrics


def compute_metrics_by_label(
    y_true: np.ndarray,
    y_pred_raw: np.ndarray,
    service_lo: float = 0.5,
    service_hi: float = 5.0,
) -> Dict[str, Dict[str, float]]:
    y_true = ensure_1d_labels(y_true)
    y_pred_raw = np.asarray(y_pred_raw, dtype=np.float32)

    if y_pred_raw.ndim == 0:
        y_pred_raw = y_pred_raw.reshape(1)
    else:
        y_pred_raw = y_pred_raw.reshape(-1)

    n = min(len(y_true), len(y_pred_raw))
    y_true = y_true[:n]
    y_pred_raw = y_pred_raw[:n]

    valid_mask = np.isfinite(y_true) & np.isfinite(y_pred_raw)
    y_true = y_true[valid_mask]
    y_pred_raw = y_pred_raw[valid_mask]

    result: Dict[str, Dict[str, float]] = {}
    if len(y_true) == 0:
        return result

    for label in sorted(set(y_true.tolist())):
        mask = y_true == label
        yt = y_true[mask]
        yp = y_pred_raw[mask]

        yp_clip = np.array([clip_score(float(x), 0.0, 5.0) for x in yp], dtype=np.float32)
        yp_service = np.array(
            [regression_to_service_score(float(x), lo=service_lo, hi=service_hi) for x in yp_clip],
            dtype=np.float32,
        )

        mae = mean_absolute_error(yt, yp_clip)
        rmse = math.sqrt(mean_squared_error(yt, yp_clip))
        within_05 = float(np.mean(np.abs(yt - yp_service) <= 0.5))
        within_10 = float(np.mean(np.abs(yt - yp_service) <= 1.0))
        mean_pred = float(np.mean(yp_clip))
        mean_service = float(np.mean(yp_service))

        result[str(label)] = {
            "count": int(mask.sum()),
            "mae": float(mae),
            "rmse": float(rmse),
            "within_0.5": float(within_05),
            "within_1.0": float(within_10),
            "mean_pred_raw_clipped": mean_pred,
            "mean_pred_service": mean_service,
        }

    return result


# =========================================================
# 모델
# =========================================================
class ElectraMultiTaskRegressor(nn.Module):
    def __init__(
        self,
        model_name: str,
        dropout: float = 0.1,
        aux_loss_alpha: float = 0.6,
        low_score_pos_weight: float = 1.0,
    ):
        super().__init__()
        self.backbone = AutoModel.from_pretrained(model_name)
        hidden_size = self.backbone.config.hidden_size

        self.dropout = nn.Dropout(dropout)

        self.reg_head = nn.Sequential(
            nn.Linear(hidden_size, hidden_size),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_size, 1),
        )

        self.low_score_head = nn.Sequential(
            nn.Linear(hidden_size, hidden_size // 2),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_size // 2, 1),
        )

        self.aux_loss_alpha = float(aux_loss_alpha)
        self.register_buffer(
            "low_score_pos_weight_tensor",
            torch.tensor([float(low_score_pos_weight)], dtype=torch.float),
        )

    def forward(
        self,
        input_ids=None,
        attention_mask=None,
        labels=None,
        sample_weight=None,
        low_score_label=None,
    ):
        outputs = self.backbone(
            input_ids=input_ids,
            attention_mask=attention_mask,
        )

        cls_output = outputs.last_hidden_state[:, 0, :]
        x = self.dropout(cls_output)

        reg_logits = self.reg_head(x).squeeze(-1)
        low_score_logits = self.low_score_head(x).squeeze(-1)

        loss = None

        if labels is not None:
            labels = labels.float()

            if sample_weight is not None:
                sample_weight = sample_weight.float()
                per_sample_reg_loss = nn.SmoothL1Loss(reduction="none")(reg_logits, labels)
                reg_loss = (per_sample_reg_loss * sample_weight).sum() / sample_weight.sum()
            else:
                reg_loss = nn.SmoothL1Loss()(reg_logits, labels)

            if low_score_label is not None:
                low_score_label = low_score_label.float()
                bce = nn.BCEWithLogitsLoss(pos_weight=self.low_score_pos_weight_tensor)
                aux_loss = bce(low_score_logits, low_score_label)
                loss = reg_loss + self.aux_loss_alpha * aux_loss
            else:
                loss = reg_loss

        combined_logits = torch.stack([reg_logits, low_score_logits], dim=-1)

        return {
            "loss": loss,
            "logits": combined_logits,
        }


# =========================================================
# 데이터셋 / 콜레이터
# =========================================================
def build_datasets(rows: List[Dict[str, Any]], tokenizer, max_length: int, low_score_threshold: float):
    train_rows, temp_rows = train_test_split(
        rows,
        test_size=0.2,
        random_state=42,
        stratify=[stratify_label(x["label"]) for x in rows],
    )

    valid_rows, test_rows = train_test_split(
        temp_rows,
        test_size=0.5,
        random_state=42,
        stratify=[stratify_label(x["label"]) for x in temp_rows],
    )

    reg_weight_map = build_regression_weight_map(train_rows)
    train_rows_aug = attach_training_fields(
        train_rows,
        reg_weight_map=reg_weight_map,
        low_score_threshold=low_score_threshold,
    )

    low_score_pos_weight = compute_low_score_pos_weight(
        train_rows,
        low_score_threshold=low_score_threshold,
    )

    print("[INFO] regression_weight_map:", reg_weight_map)
    print("[INFO] low_score_threshold:", low_score_threshold)
    print("[INFO] low_score_pos_weight:", low_score_pos_weight)

    def tokenize_fn(batch):
        enc = tokenizer(
            batch["text"],
            truncation=True,
            padding=False,
            max_length=max_length,
        )
        enc["labels"] = batch["label"]

        if "sample_weight" in batch:
            enc["sample_weight"] = batch["sample_weight"]
        if "low_score_label" in batch:
            enc["low_score_label"] = batch["low_score_label"]

        return enc

    train_ds = Dataset.from_list(train_rows_aug).map(tokenize_fn, batched=True)
    valid_ds = Dataset.from_list(valid_rows).map(tokenize_fn, batched=True)
    test_ds = Dataset.from_list(test_rows).map(tokenize_fn, batched=True)

    train_keep_cols = ["input_ids", "attention_mask", "labels", "sample_weight", "low_score_label"]
    eval_keep_cols = ["input_ids", "attention_mask", "labels"]

    train_ds = train_ds.remove_columns([c for c in train_ds.column_names if c not in train_keep_cols])
    valid_ds = valid_ds.remove_columns([c for c in valid_ds.column_names if c not in eval_keep_cols])
    test_ds = test_ds.remove_columns([c for c in test_ds.column_names if c not in eval_keep_cols])

    return (
        train_ds,
        valid_ds,
        test_ds,
        train_rows,
        valid_rows,
        test_rows,
        reg_weight_map,
        low_score_pos_weight,
    )


@dataclass
class DataCollatorForMultiTask:
    tokenizer: AutoTokenizer

    def __call__(self, features):
        labels = [f["labels"] for f in features]

        batch = self.tokenizer.pad(
            [
                {k: v for k, v in f.items() if k not in ["labels", "sample_weight", "low_score_label"]}
                for f in features
            ],
            padding=True,
            return_tensors="pt",
        )
        batch["labels"] = torch.tensor(labels, dtype=torch.float)

        if "sample_weight" in features[0]:
            batch["sample_weight"] = torch.tensor(
                [f["sample_weight"] for f in features],
                dtype=torch.float,
            )

        if "low_score_label" in features[0]:
            batch["low_score_label"] = torch.tensor(
                [f["low_score_label"] for f in features],
                dtype=torch.float,
            )

        return batch


# =========================================================
# 저장 / 로드
# =========================================================
def contiguous_state_dict(model: nn.Module) -> Dict[str, torch.Tensor]:
    state = model.state_dict()
    new_state = {}
    for k, v in state.items():
        if isinstance(v, torch.Tensor):
            new_state[k] = v.detach().cpu().contiguous()
        else:
            new_state[k] = v
    return new_state


def save_final_model(
    model: nn.Module,
    tokenizer,
    save_dir: str,
    base_model_name: str,
    reg_weight_map: Dict[float, float],
    service_score_min: float,
    service_score_max: float,
    dropout: float,
    aux_loss_alpha: float,
    low_score_threshold: float,
    low_score_pos_weight: float,
):
    ensure_dir(save_dir)

    model_to_save = model.module if hasattr(model, "module") else model

    meta = {
        "base_model_name": base_model_name,
        "model_class": "ElectraMultiTaskRegressor",
        "service_score_min": service_score_min,
        "service_score_max": service_score_max,
        "dropout": dropout,
        "aux_loss_alpha": aux_loss_alpha,
        "low_score_threshold": low_score_threshold,
        "low_score_pos_weight": low_score_pos_weight,
        "regression_weight_map": reg_weight_map,
    }
    save_json(os.path.join(save_dir, "model_meta.json"), meta)

    if hasattr(model_to_save, "backbone") and hasattr(model_to_save.backbone, "config"):
        model_to_save.backbone.config.save_pretrained(save_dir)

    tokenizer.save_pretrained(save_dir)
    torch.save(contiguous_state_dict(model_to_save), os.path.join(save_dir, "pytorch_model.bin"))


def load_trained_model(model_dir: str):
    meta_path = os.path.join(model_dir, "model_meta.json")
    if not os.path.exists(meta_path):
        raise FileNotFoundError(f"model_meta.json not found: {meta_path}")

    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    model = ElectraMultiTaskRegressor(
        model_name=meta["base_model_name"],
        dropout=float(meta.get("dropout", 0.1)),
        aux_loss_alpha=float(meta.get("aux_loss_alpha", 0.6)),
        low_score_pos_weight=float(meta.get("low_score_pos_weight", 1.0)),
    )

    state_path = os.path.join(model_dir, "pytorch_model.bin")
    state_dict = torch.load(state_path, map_location="cpu")
    model.load_state_dict(state_dict, strict=True)
    return model, meta


# =========================================================
# TrainingArguments
# =========================================================
def build_training_arguments(args) -> TrainingArguments:
    sig = inspect.signature(TrainingArguments.__init__)
    params = sig.parameters

    kwargs = {
        "output_dir": args.output_dir,
        "num_train_epochs": args.epochs,
        "learning_rate": args.lr,
        "per_device_train_batch_size": args.batch_size,
        "per_device_eval_batch_size": args.batch_size,
        "weight_decay": args.weight_decay,
        "report_to": "none",
    }

    if "overwrite_output_dir" in params:
        kwargs["overwrite_output_dir"] = True

    if "evaluation_strategy" in params:
        kwargs["evaluation_strategy"] = "epoch"
    elif "eval_strategy" in params:
        kwargs["eval_strategy"] = "epoch"

    if "save_strategy" in params:
        kwargs["save_strategy"] = "no"

    if "logging_strategy" in params:
        kwargs["logging_strategy"] = "steps"

    if "logging_steps" in params:
        kwargs["logging_steps"] = 50

    if "fp16" in params:
        kwargs["fp16"] = torch.cuda.is_available()

    if "save_safetensors" in params:
        kwargs["save_safetensors"] = False

    return TrainingArguments(**kwargs)


# =========================================================
# 결과 저장
# =========================================================
def save_preview_predictions(
    save_path: str,
    rows: List[Dict[str, Any]],
    preds: np.ndarray,
    service_score_min: float,
    service_score_max: float,
    limit: int = 100,
):
    preview = []

    preds = ensure_2col_predictions(preds)

    if preds.shape[1] == 1:
        reg_preds = preds[:, 0]
        low_logits = np.zeros_like(reg_preds)
    else:
        reg_preds = preds[:, 0]
        low_logits = preds[:, 1]

    low_probs = 1.0 / (1.0 + np.exp(-low_logits))

    for row, pred_raw, low_prob in zip(rows[:limit], reg_preds[:limit], low_probs[:limit]):
        pred_raw = float(pred_raw)
        pred_clip = clip_score(pred_raw, 0.0, 5.0)
        pred_service = regression_to_service_score(
            pred_clip,
            lo=service_score_min,
            hi=service_score_max,
        )

        preview.append(
            {
                "text": row["text"][:300],
                "label": float(row["label"]),
                "pred_raw": float(pred_raw),
                "pred_clip": float(pred_clip),
                "pred_service": float(pred_service),
                "pred_class_1to5": int(regression_to_class_1to5(pred_clip)),
                "low_score_prob": float(low_prob),
                "place_name": row.get("place_name", ""),
                "bakery_id": row.get("bakery_id", ""),
            }
        )

    save_json(save_path, preview)


# =========================================================
# 추론
# =========================================================
def predict_single(model_dir: str, text: str, max_length: int = 256) -> Dict[str, float]:
    device = "cuda" if torch.cuda.is_available() else "cpu"

    tokenizer = AutoTokenizer.from_pretrained(model_dir)
    model, meta = load_trained_model(model_dir)
    model.to(device)
    model.eval()

    text = normalize_korean_review(text)

    enc = tokenizer(
        text,
        truncation=True,
        max_length=max_length,
        return_tensors="pt",
    )
    enc = {k: v.to(device) for k, v in enc.items()}

    with torch.no_grad():
        output = model(**enc)
        logits = output["logits"]
        logits = ensure_2col_predictions(logits.detach().cpu().numpy())
        pred_raw = float(logits[0, 0])
        low_logit = float(logits[0, 1]) if logits.shape[1] > 1 else 0.0

    service_score_min = float(meta.get("service_score_min", 0.5))
    service_score_max = float(meta.get("service_score_max", 5.0))

    pred_clip = clip_score(pred_raw, 0.0, 5.0)
    pred_service = regression_to_service_score(
        pred_clip,
        lo=service_score_min,
        hi=service_score_max,
    )
    low_score_prob = 1.0 / (1.0 + math.exp(-low_logit))

    return {
        "pred_raw": float(pred_raw),
        "pred_clip": float(pred_clip),
        "pred_service": float(pred_service),
        "pred_class_1to5": int(regression_to_class_1to5(pred_clip)),
        "low_score_prob": float(low_score_prob),
    }


# =========================================================
# 학습
# =========================================================
def train(args):
    seed_everything(args.seed)

    if args.reset_output_dir and os.path.exists(args.output_dir):
        print(f"[INFO] remove existing output_dir: {args.output_dir}")
        shutil.rmtree(args.output_dir)

    ensure_dir(args.output_dir)

    rows = load_jsonl(args.data_path)
    if not rows:
        raise ValueError("유효한 학습 데이터가 없습니다.")

    score_dist = summarize_score_distribution(rows)

    print(f"[INFO] loaded rows = {len(rows)}")
    print(f"[INFO] score distribution: {score_dist}")

    save_json(
        os.path.join(args.output_dir, "data_preview.json"),
        {
            "num_rows": len(rows),
            "score_distribution": score_dist,
            "sample": rows[:3],
        },
    )

    tokenizer = AutoTokenizer.from_pretrained(args.model_name)

    (
        train_ds,
        valid_ds,
        test_ds,
        train_rows,
        valid_rows,
        test_rows,
        reg_weight_map,
        low_score_pos_weight,
    ) = build_datasets(
        rows=rows,
        tokenizer=tokenizer,
        max_length=args.max_length,
        low_score_threshold=args.low_score_threshold,
    )

    print(f"[INFO] train={len(train_ds)}, valid={len(valid_ds)}, test={len(test_ds)}")

    model = ElectraMultiTaskRegressor(
        model_name=args.model_name,
        dropout=args.dropout,
        aux_loss_alpha=args.aux_loss_alpha,
        low_score_pos_weight=low_score_pos_weight,
    )

    training_args = build_training_arguments(args)

    trainer_kwargs = {
        "model": model,
        "args": training_args,
        "train_dataset": train_ds,
        "eval_dataset": valid_ds,
        "data_collator": DataCollatorForMultiTask(tokenizer),
        "compute_metrics": compute_metrics,
    }

    trainer_sig = inspect.signature(Trainer.__init__)
    if "tokenizer" in trainer_sig.parameters:
        trainer_kwargs["tokenizer"] = tokenizer

    trainer = Trainer(**trainer_kwargs)
    trainer.train()

    valid_pred = trainer.predict(valid_ds)
    test_pred = trainer.predict(test_ds)

    valid_preds = ensure_2col_predictions(unpack_prediction_output(valid_pred.predictions))
    test_preds = ensure_2col_predictions(unpack_prediction_output(test_pred.predictions))

    # label_ids는 사용하지 않고 원본 rows에서 직접 정답 추출
    valid_labels = np.array([float(r["label"]) for r in valid_rows], dtype=np.float32)
    test_labels = np.array([float(r["label"]) for r in test_rows], dtype=np.float32)

    if valid_preds.shape[1] == 1:
        valid_reg_preds = valid_preds[:, 0]
        valid_low_logits = np.zeros_like(valid_reg_preds)
    else:
        valid_reg_preds = valid_preds[:, 0]
        valid_low_logits = valid_preds[:, 1]

    if test_preds.shape[1] == 1:
        test_reg_preds = test_preds[:, 0]
        test_low_logits = np.zeros_like(test_reg_preds)
    else:
        test_reg_preds = test_preds[:, 0]
        test_low_logits = test_preds[:, 1]

    valid_metrics = {}
    valid_metrics.update(
        compute_regression_metrics(
            valid_labels,
            valid_reg_preds,
            service_lo=args.service_score_min,
            service_hi=args.service_score_max,
        )
    )
    valid_metrics.update(
        compute_binary_metrics(
            np.array(
                [make_low_score_label(float(x), threshold=args.low_score_threshold) for x in valid_labels],
                dtype=np.int64,
            ),
            valid_low_logits,
        )
    )

    test_metrics = {}
    test_metrics.update(
        compute_regression_metrics(
            test_labels,
            test_reg_preds,
            service_lo=args.service_score_min,
            service_hi=args.service_score_max,
        )
    )
    test_metrics.update(
        compute_binary_metrics(
            np.array(
                [make_low_score_label(float(x), threshold=args.low_score_threshold) for x in test_labels],
                dtype=np.int64,
            ),
            test_low_logits,
        )
    )

    valid_metrics_by_label = compute_metrics_by_label(
        valid_labels,
        valid_reg_preds,
        service_lo=args.service_score_min,
        service_hi=args.service_score_max,
    )
    test_metrics_by_label = compute_metrics_by_label(
        test_labels,
        test_reg_preds,
        service_lo=args.service_score_min,
        service_hi=args.service_score_max,
    )

    print("[VALID]", valid_metrics)
    print("[TEST]", test_metrics)

    save_json(os.path.join(args.output_dir, "valid_metrics.json"), valid_metrics)
    save_json(os.path.join(args.output_dir, "test_metrics.json"), test_metrics)
    save_json(os.path.join(args.output_dir, "valid_metrics_by_label.json"), valid_metrics_by_label)
    save_json(os.path.join(args.output_dir, "test_metrics_by_label.json"), test_metrics_by_label)

    best_dir = os.path.join(args.output_dir, "best_model")
    save_final_model(
        model=trainer.model,
        tokenizer=tokenizer,
        save_dir=best_dir,
        base_model_name=args.model_name,
        reg_weight_map=reg_weight_map,
        service_score_min=args.service_score_min,
        service_score_max=args.service_score_max,
        dropout=args.dropout,
        aux_loss_alpha=args.aux_loss_alpha,
        low_score_threshold=args.low_score_threshold,
        low_score_pos_weight=low_score_pos_weight,
    )

    save_preview_predictions(
        save_path=os.path.join(args.output_dir, "test_predictions_preview.json"),
        rows=test_rows,
        preds=test_preds,
        service_score_min=args.service_score_min,
        service_score_max=args.service_score_max,
        limit=100,
    )

    print(f"[DONE] saved to: {args.output_dir}")
    print(f"[DONE] best_model: {best_dir}")


# =========================================================
# predict 모드
# =========================================================
def predict_mode(args):
    if not args.model_dir:
        raise ValueError("--mode predict 에서는 --model_dir 이 필요합니다.")
    if not args.predict_text:
        raise ValueError("--mode predict 에서는 --predict_text 가 필요합니다.")

    result = predict_single(
        model_dir=args.model_dir,
        text=args.predict_text,
        max_length=args.max_length,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


# =========================================================
# 인자
# =========================================================
def parse_args():
    parser = argparse.ArgumentParser()

    parser.add_argument("--mode", type=str, default="train", choices=["train", "predict"])

    parser.add_argument("--data_path", type=str, default="./kakao_reviews.jsonl")
    parser.add_argument("--model_name", type=str, default="snunlp/KR-ELECTRA-discriminator")
    parser.add_argument("--output_dir", type=str, default="./outputs/kr_electra_rating_v3")

    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch_size", type=int, default=16)
    parser.add_argument("--max_length", type=int, default=256)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--weight_decay", type=float, default=0.01)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--reset_output_dir", action="store_true")

    parser.add_argument("--service_score_min", type=float, default=0.5)
    parser.add_argument("--service_score_max", type=float, default=5.0)

    parser.add_argument("--low_score_threshold", type=float, default=2.0)
    parser.add_argument("--aux_loss_alpha", type=float, default=0.6)

    parser.add_argument("--model_dir", type=str, default=None)
    parser.add_argument("--predict_text", type=str, default=None)

    return parser.parse_args()


def main():
    args = parse_args()

    if args.mode == "train":
        train(args)
    else:
        predict_mode(args)


if __name__ == "__main__":
    main()