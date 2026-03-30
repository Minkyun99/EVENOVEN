# -*- coding: utf-8 -*-
import json
import re
from pathlib import Path
from typing import Dict, Any


def load_slang_lexicon(path: str | None = None) -> Dict[str, Any]:
    if path is None:
        root_dir = Path(__file__).resolve().parent.parent
        path = root_dir / "slang_lexicon.json"
    else:
        path = Path(path)

    if not path.exists():
        raise FileNotFoundError(f"slang lexicon 파일이 없습니다: {path}")

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _count_occurrences(text: str, terms) -> int:
    count = 0
    for term in terms:
        if term in text:
            count += text.count(term)
    return count


def extract_slang_features(text: str, lexicon: Dict[str, Any]) -> Dict[str, float]:
    text = str(text)

    intensifiers = lexicon.get("intensifiers", {})
    positive_slang = lexicon.get("positive_slang", {})
    negative_slang = lexicon.get("negative_slang", {})
    softeners = lexicon.get("softeners", {})
    positive_patterns = lexicon.get("positive_patterns", [])
    negative_patterns = lexicon.get("negative_patterns", [])

    intensifier_count = _count_occurrences(text, intensifiers.keys())
    positive_slang_count = _count_occurrences(text, positive_slang.keys())
    negative_slang_count = _count_occurrences(text, negative_slang.keys())
    softener_count = _count_occurrences(text, softeners.keys())
    positive_pattern_count = _count_occurrences(text, positive_patterns)
    negative_pattern_count = _count_occurrences(text, negative_patterns)

    intensity_score = 1.0
    for term, weight in intensifiers.items():
        if term in text:
            intensity_score *= float(weight)

    softening_score = 1.0
    for term, weight in softeners.items():
        if term in text:
            softening_score *= float(weight)

    positive_score = 0.0
    for term, weight in positive_slang.items():
        if term in text:
            positive_score += float(weight)

    negative_score = 0.0
    for term, weight in negative_slang.items():
        if term in text:
            negative_score += abs(float(weight))

    return {
        "intensifier_count": float(intensifier_count),
        "positive_slang_count": float(positive_slang_count),
        "negative_slang_count": float(negative_slang_count),
        "softener_count": float(softener_count),
        "positive_pattern_count": float(positive_pattern_count),
        "negative_pattern_count": float(negative_pattern_count),
        "intensity_score": float(intensity_score),
        "softening_score": float(softening_score),
        "positive_score": float(positive_score),
        "negative_score": float(negative_score),
    }


def build_slang_tags(features: Dict[str, float]) -> str:
    tags = []

    if features["intensifier_count"] > 0:
        tags.append("[INTENSIFY]")
    if features["positive_slang_count"] > 0:
        tags.append("[SLANG_POS]")
    if features["negative_slang_count"] > 0:
        tags.append("[SLANG_NEG]")
    if features["softener_count"] > 0:
        tags.append("[SOFTENER]")
    if features["positive_pattern_count"] > 0:
        tags.append("[PATTERN_POS]")
    if features["negative_pattern_count"] > 0:
        tags.append("[PATTERN_NEG]")

    return " ".join(tags)


def enrich_text_with_slang_tags(text: str, lexicon: Dict[str, Any]) -> str:
    features = extract_slang_features(text, lexicon)
    tags = build_slang_tags(features)
    if not tags:
        return text
    return f"{text} {tags}"


def build_feature_vector(features: Dict[str, float]) -> list[float]:
    return [
        features["intensifier_count"],
        features["positive_slang_count"],
        features["negative_slang_count"],
        features["softener_count"],
        features["positive_pattern_count"],
        features["negative_pattern_count"],
        features["intensity_score"],
        features["softening_score"],
        features["positive_score"],
        features["negative_score"],
    ]