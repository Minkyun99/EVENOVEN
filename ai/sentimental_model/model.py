# -*- coding: utf-8 -*-
"""
KR-ELECTRA 기반 리뷰 평점 회귀 모델

입력
- jsonl 파일
- text field: review_content
- label field: score 또는 score_original

기능
- 학습(train)
- 단건 추론(predict)
- transformers 버전 차이 완화
- safetensors 저장 오류 회피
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


def normalize_korean_review(text: str) -> str:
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


def clip_score(x: float, lo: float = 1.0, hi: float = 5.0) -> float:
    return max(lo, min(hi, x))


def round_to_half(x: float) -> float:
    return round(x * 2.0) / 2.0


def regression_to_class_1to5(x: float) -> int:
    x = clip_score(float(x), 1.0, 5.0)
    return int(round(x))


def save_json(path: str, data: Any):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# =========================================================
# 데이터 로드
# =========================================================
def load_jsonl(path: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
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
        score = float(row["label"])
        dist[score] = dist.get(score, 0) + 1
    return dict(sorted(dist.items(), key=lambda x: x[0]))


def stratify_label(score: float) -> int:
    return int(round(float(score)))


# =========================================================
# 메트릭
# =========================================================
def compute_metrics_detail(y_true: np.ndarray, y_pred_raw: np.ndarray) -> Dict[str, float]:
    y_true = np.asarray(y_true, dtype=np.float32)
    y_pred_raw = np.asarray(y_pred_raw, dtype=np.float32)

    y_pred_clip = np.array([clip_score(float(x), 1.0, 5.0) for x in y_pred_raw], dtype=np.float32)
    y_pred_half = np.array([round_to_half(float(x)) for x in y_pred_clip], dtype=np.float32)

    y_pred_cls = np.array([regression_to_class_1to5(float(x)) for x in y_pred_clip], dtype=np.int64)
    y_true_cls = np.array([int(round(float(x))) for x in y_true], dtype=np.int64)

    mae = mean_absolute_error(y_true, y_pred_clip)
    rmse = math.sqrt(mean_squared_error(y_true, y_pred_clip))
    acc_exact = accuracy_score(y_true_cls, y_pred_cls)
    macro_f1 = f1_score(y_true_cls, y_pred_cls, average="macro")
    qwk = cohen_kappa_score(y_true_cls, y_pred_cls, weights="quadratic")

    within_05 = float(np.mean(np.abs(y_true - y_pred_half) <= 0.5))
    within_10 = float(np.mean(np.abs(y_true - y_pred_half) <= 1.0))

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

    def forward(self, input_ids=None, attention_mask=None, labels=None):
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

    def tokenize_fn(batch):
        enc = tokenizer(
            batch["text"],
            truncation=True,
            padding=False,
            max_length=max_length,
        )
        enc["labels"] = batch["label"]
        return enc

    train_ds = Dataset.from_list(train_rows).map(tokenize_fn, batched=True)
    valid_ds = Dataset.from_list(valid_rows).map(tokenize_fn, batched=True)
    test_ds = Dataset.from_list(test_rows).map(tokenize_fn, batched=True)

    keep_cols = ["input_ids", "attention_mask", "labels"]
    train_ds = train_ds.remove_columns([c for c in train_ds.column_names if c not in keep_cols])
    valid_ds = valid_ds.remove_columns([c for c in valid_ds.column_names if c not in keep_cols])
    test_ds = test_ds.remove_columns([c for c in test_ds.column_names if c not in keep_cols])

    return train_ds, valid_ds, test_ds, train_rows, valid_rows, test_rows


@dataclass
class DataCollatorForRegression:
    tokenizer: AutoTokenizer

    def __call__(self, features):
        labels = [f["labels"] for f in features]
        batch = self.tokenizer.pad(
            [{k: v for k, v in f.items() if k != "labels"} for f in features],
            padding=True,
            return_tensors="pt",
        )
        batch["labels"] = torch.tensor(labels, dtype=torch.float)
        return batch


# =========================================================
# 저장 관련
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


def save_final_model(model: nn.Module, tokenizer, save_dir: str, base_model_name: str):
    ensure_dir(save_dir)

    model_to_save = model.module if hasattr(model, "module") else model

    # 모델 설정 저장용
    with open(os.path.join(save_dir, "model_meta.json"), "w", encoding="utf-8") as f:
        json.dump(
            {
                "base_model_name": base_model_name,
                "model_class": "ElectraRegressor",
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    # backbone config 저장
    if hasattr(model_to_save, "backbone") and hasattr(model_to_save.backbone, "config"):
        model_to_save.backbone.config.save_pretrained(save_dir)

    # tokenizer 저장
    tokenizer.save_pretrained(save_dir)

    # 가중치 직접 저장
    torch.save(contiguous_state_dict(model_to_save), os.path.join(save_dir, "pytorch_model.bin"))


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

    # 중간 checkpoint 저장 완전 비활성화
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
# 예측 결과 저장
# =========================================================
def save_preview_predictions(save_path: str, rows: List[Dict[str, Any]], preds: np.ndarray, limit: int = 100):
    preview = []
    for row, pred in zip(rows[:limit], preds[:limit]):
        pred_raw = float(pred)
        pred_clip = clip_score(pred_raw, 1.0, 5.0)

        preview.append(
            {
                "text": row["text"][:300],
                "label": float(row["label"]),
                "pred_raw": pred_raw,
                "pred_clip": float(pred_clip),
                "pred_half": float(round_to_half(pred_clip)),
                "pred_class_1to5": int(regression_to_class_1to5(pred_clip)),
                "place_name": row.get("place_name", ""),
                "bakery_id": row.get("bakery_id", ""),
            }
        )

    save_json(save_path, preview)


# =========================================================
# 추론
# =========================================================
def load_trained_model(model_dir: str, dropout: float = 0.1):
    meta_path = os.path.join(model_dir, "model_meta.json")
    if not os.path.exists(meta_path):
        raise FileNotFoundError(f"model_meta.json not found: {meta_path}")

    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    base_model_name = meta["base_model_name"]

    model = ElectraRegressor(model_name=base_model_name, dropout=dropout)

    state_path = os.path.join(model_dir, "pytorch_model.bin")
    state_dict = torch.load(state_path, map_location="cpu")
    model.load_state_dict(state_dict, strict=True)
    return model


def predict_single(model_dir: str, text: str, max_length: int = 256, dropout: float = 0.1) -> Dict[str, float]:
    device = "cuda" if torch.cuda.is_available() else "cpu"

    tokenizer = AutoTokenizer.from_pretrained(model_dir)
    model = load_trained_model(model_dir, dropout=dropout)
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

    pred_clip = clip_score(pred_raw, 1.0, 5.0)
    pred_half = round_to_half(pred_clip)

    return {
        "pred_raw": float(pred_raw),
        "pred_clip": float(pred_clip),
        "pred_half": float(pred_half),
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

    train_ds, valid_ds, test_ds, train_rows, valid_rows, test_rows = build_datasets(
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

    valid_metrics = compute_metrics_detail(valid_labels, valid_preds)
    test_metrics = compute_metrics_detail(test_labels, test_preds)

    print("[VALID]", valid_metrics)
    print("[TEST]", test_metrics)

    save_json(os.path.join(args.output_dir, "valid_metrics.json"), valid_metrics)
    save_json(os.path.join(args.output_dir, "test_metrics.json"), test_metrics)

    best_dir = os.path.join(args.output_dir, "best_model")
    save_final_model(model=trainer.model, tokenizer=tokenizer, save_dir=best_dir, base_model_name=args.model_name)

    save_preview_predictions(
        save_path=os.path.join(args.output_dir, "test_predictions_preview.json"),
        rows=test_rows,
        preds=test_preds,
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
        dropout=args.dropout,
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
    parser.add_argument("--output_dir", type=str, default="./outputs/kr_electra_rating")

    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch_size", type=int, default=16)
    parser.add_argument("--max_length", type=int, default=256)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--weight_decay", type=float, default=0.01)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--reset_output_dir", action="store_true")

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