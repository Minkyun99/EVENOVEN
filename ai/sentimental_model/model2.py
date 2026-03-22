# -*- coding: utf-8 -*-
"""
KR-ELECTRA 기반 리뷰 평점 회귀 모델 (저평점 강화 + 서비스 점수 0.5 단위)

입력
- jsonl 파일
- text field: review_content
- label field: score 또는 score_original

기능
- train: 학습
- predict: 단건 추론
- weighted regression (저평점 강화)
- 0~5 범위 서비스 점수 반환 (0.5 단위)
- safetensors 저장 오류 회피를 위해 최종 모델 직접 저장

권장 실행 예시

1) 학습
python model2.py --mode train --data_path ./kakao_reviews.jsonl --model_name snunlp/KR-ELECTRA-discriminator --output_dir ./outputs/kr_electra_rating_v2 --epochs 5 --batch_size 16 --max_length 256 --lr 2e-5 --reset_output_dir

2) 추론
python model2.py --mode predict --model_dir ./outputs/kr_electra_rating_v2/best_model --predict_text "빵이 진짜 맛있고 또 가고 싶어요."

3) 점수대별 결과 확인 파일
- valid_metrics.json
- test_metrics.json
- valid_metrics_by_label.json
- test_metrics_by_label.json
- test_predictions_preview.json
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
from typing import Dict, List, Any, Tuple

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
    감정 신호는 최대한 유지하고, 과도한 반복만 축약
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
    """
    서비스 노출용 점수
    - 현재 학습 라벨에 0점이 없으므로 기본은 0.5~5.0 권장
    """
    x = clip_score(float(x), lo=lo, hi=hi)
    return round_to_half(x)


def regression_to_class_1to5(x: float) -> int:
    x = clip_score(float(x), 1.0, 5.0)
    return int(round(x))


def stratify_label(score: float) -> int:
    return int(round(float(score)))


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
# 저평점 강화 가중치
# =========================================================
def build_label_weight_map(
    train_rows: List[Dict[str, Any]],
    inv_freq_power: float = 0.5,
    low_score_boost_map: Dict[float, float] | None = None,
    max_weight: float = 5.0,
) -> Dict[float, float]:
    """
    클래스 빈도 역비율 + 저평점 보너스
    """
    if low_score_boost_map is None:
        low_score_boost_map = {
            1.0: 2.3,
            2.0: 1.9,
            3.0: 1.2,
            4.0: 1.0,
            5.0: 1.0,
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


def attach_sample_weights(rows: List[Dict[str, Any]], label_weight_map: Dict[float, float]):
    out = []
    for row in rows:
        r = dict(row)
        r["sample_weight"] = float(label_weight_map.get(float(r["label"]), 1.0))
        out.append(r)
    return out


# =========================================================
# 메트릭
# =========================================================
def compute_metrics_detail(
    y_true: np.ndarray,
    y_pred_raw: np.ndarray,
    service_lo: float = 0.5,
    service_hi: float = 5.0,
) -> Dict[str, float]:
    y_true = np.asarray(y_true, dtype=np.float32)
    y_pred_raw = np.asarray(y_pred_raw, dtype=np.float32)

    y_pred_clip = np.array([clip_score(float(x), 0.0, 5.0) for x in y_pred_raw], dtype=np.float32)
    y_pred_service = np.array(
        [regression_to_service_score(float(x), lo=service_lo, hi=service_hi) for x in y_pred_clip],
        dtype=np.float32,
    )

    y_pred_cls = np.array([regression_to_class_1to5(float(x)) for x in y_pred_clip], dtype=np.int64)
    y_true_cls = np.array([int(round(float(x))) for x in y_true], dtype=np.int64)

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


def compute_metrics(eval_pred):
    preds, labels = eval_pred
    if isinstance(preds, tuple):
        preds = preds[0]

    preds = np.squeeze(preds)
    labels = np.squeeze(labels)
    return compute_metrics_detail(labels, preds)


def compute_metrics_by_label(
    y_true: np.ndarray,
    y_pred_raw: np.ndarray,
    service_lo: float = 0.5,
    service_hi: float = 5.0,
) -> Dict[str, Dict[str, float]]:
    y_true = np.asarray(y_true, dtype=np.float32)
    y_pred_raw = np.asarray(y_pred_raw, dtype=np.float32)

    result: Dict[str, Dict[str, float]] = {}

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
class ElectraRegressor(nn.Module):
    def __init__(self, model_name: str, dropout: float = 0.1):
        super().__init__()
        self.backbone = AutoModel.from_pretrained(model_name)
        hidden_size = self.backbone.config.hidden_size

        self.dropout = nn.Dropout(dropout)
        self.regressor = nn.Sequential(
            nn.Linear(hidden_size, hidden_size),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_size, 1),
        )

    def forward(self, input_ids=None, attention_mask=None, labels=None, sample_weight=None):
        outputs = self.backbone(
            input_ids=input_ids,
            attention_mask=attention_mask,
        )

        cls_output = outputs.last_hidden_state[:, 0, :]
        x = self.dropout(cls_output)
        logits = self.regressor(x).squeeze(-1)

        loss = None
        if labels is not None:
            labels = labels.float()

            if sample_weight is not None:
                sample_weight = sample_weight.float()
                per_sample_loss = nn.SmoothL1Loss(reduction="none")(logits, labels)
                loss = (per_sample_loss * sample_weight).sum() / sample_weight.sum()
            else:
                loss = nn.SmoothL1Loss()(logits, labels)

        return {"loss": loss, "logits": logits}


# =========================================================
# 데이터셋 / 콜레이터
# =========================================================
def build_datasets(rows: List[Dict[str, Any]], tokenizer, max_length: int):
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

    label_weight_map = build_label_weight_map(train_rows)
    train_rows = attach_sample_weights(train_rows, label_weight_map)

    print("[INFO] label_weight_map:", label_weight_map)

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

        return enc

    train_ds = Dataset.from_list(train_rows).map(tokenize_fn, batched=True)
    valid_ds = Dataset.from_list(valid_rows).map(tokenize_fn, batched=True)
    test_ds = Dataset.from_list(test_rows).map(tokenize_fn, batched=True)

    train_keep_cols = ["input_ids", "attention_mask", "labels", "sample_weight"]
    eval_keep_cols = ["input_ids", "attention_mask", "labels"]

    train_ds = train_ds.remove_columns([c for c in train_ds.column_names if c not in train_keep_cols])
    valid_ds = valid_ds.remove_columns([c for c in valid_ds.column_names if c not in eval_keep_cols])
    test_ds = test_ds.remove_columns([c for c in test_ds.column_names if c not in eval_keep_cols])

    return train_ds, valid_ds, test_ds, train_rows, valid_rows, test_rows, label_weight_map


@dataclass
class DataCollatorForRegression:
    tokenizer: AutoTokenizer

    def __call__(self, features):
        labels = [f["labels"] for f in features]

        batch = self.tokenizer.pad(
            [{k: v for k, v in f.items() if k not in ["labels", "sample_weight"]} for f in features],
            padding=True,
            return_tensors="pt",
        )
        batch["labels"] = torch.tensor(labels, dtype=torch.float)

        if "sample_weight" in features[0]:
            batch["sample_weight"] = torch.tensor(
                [f["sample_weight"] for f in features],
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
    label_weight_map: Dict[float, float],
    service_score_min: float,
    service_score_max: float,
    dropout: float,
):
    ensure_dir(save_dir)

    model_to_save = model.module if hasattr(model, "module") else model

    meta = {
        "base_model_name": base_model_name,
        "model_class": "ElectraRegressor",
        "service_score_min": service_score_min,
        "service_score_max": service_score_max,
        "dropout": dropout,
        "label_weight_map": label_weight_map,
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

    base_model_name = meta["base_model_name"]
    dropout = float(meta.get("dropout", 0.1))

    model = ElectraRegressor(model_name=base_model_name, dropout=dropout)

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

    # safetensors 관련 오류 회피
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

    for row, pred in zip(rows[:limit], preds[:limit]):
        pred_raw = float(pred)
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
        pred_raw = output["logits"].item()

    service_score_min = float(meta.get("service_score_min", 0.5))
    service_score_max = float(meta.get("service_score_max", 5.0))

    pred_clip = clip_score(pred_raw, 0.0, 5.0)
    pred_service = regression_to_service_score(
        pred_clip,
        lo=service_score_min,
        hi=service_score_max,
    )

    return {
        "pred_raw": float(pred_raw),
        "pred_clip": float(pred_clip),
        "pred_service": float(pred_service),
        "pred_class_1to5": int(regression_to_class_1to5(pred_clip)),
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
        label_weight_map,
    ) = build_datasets(
        rows=rows,
        tokenizer=tokenizer,
        max_length=args.max_length,
    )

    print(f"[INFO] train={len(train_ds)}, valid={len(valid_ds)}, test={len(test_ds)}")

    model = ElectraRegressor(model_name=args.model_name, dropout=args.dropout)
    training_args = build_training_arguments(args)

    trainer_kwargs = {
        "model": model,
        "args": training_args,
        "train_dataset": train_ds,
        "eval_dataset": valid_ds,
        "data_collator": DataCollatorForRegression(tokenizer),
        "compute_metrics": compute_metrics,
    }

    trainer_sig = inspect.signature(Trainer.__init__)
    if "tokenizer" in trainer_sig.parameters:
        trainer_kwargs["tokenizer"] = tokenizer

    trainer = Trainer(**trainer_kwargs)
    trainer.train()

    valid_pred = trainer.predict(valid_ds)
    test_pred = trainer.predict(test_ds)

    valid_preds = np.squeeze(valid_pred.predictions)
    valid_labels = np.squeeze(valid_pred.label_ids)

    test_preds = np.squeeze(test_pred.predictions)
    test_labels = np.squeeze(test_pred.label_ids)

    valid_metrics = compute_metrics_detail(
        valid_labels,
        valid_preds,
        service_lo=args.service_score_min,
        service_hi=args.service_score_max,
    )
    test_metrics = compute_metrics_detail(
        test_labels,
        test_preds,
        service_lo=args.service_score_min,
        service_hi=args.service_score_max,
    )

    valid_metrics_by_label = compute_metrics_by_label(
        valid_labels,
        valid_preds,
        service_lo=args.service_score_min,
        service_hi=args.service_score_max,
    )
    test_metrics_by_label = compute_metrics_by_label(
        test_labels,
        test_preds,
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
        label_weight_map=label_weight_map,
        service_score_min=args.service_score_min,
        service_score_max=args.service_score_max,
        dropout=args.dropout,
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
    parser.add_argument("--output_dir", type=str, default="./outputs/kr_electra_rating_v2")

    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch_size", type=int, default=16)
    parser.add_argument("--max_length", type=int, default=256)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--weight_decay", type=float, default=0.01)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--reset_output_dir", action="store_true")

    # 서비스 점수 범위
    parser.add_argument("--service_score_min", type=float, default=0.5)
    parser.add_argument("--service_score_max", type=float, default=5.0)

    # predict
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