"""Retrieval metrics and refusal-threshold selection, kept small enough to check by hand."""

import itertools
import random
from typing import Any

import numpy as np

from app.rag.types import Passage


def first_hit_rank(passages: list[Passage], gold: list[dict[str, Any]]) -> int | None:
    """1-based rank of the first passage from a gold (document, page), or None."""
    wanted = {(g["doc"], g["page"]) for g in gold}
    for rank, passage in enumerate(passages, start=1):
        if (passage.document_id, passage.page) in wanted:
            return rank
    return None


def hit_at_k(ranks: list[int | None], k: int) -> float:
    return sum(1 for r in ranks if r is not None and r <= k) / len(ranks) if ranks else 0.0


def mrr(ranks: list[int | None]) -> float:
    return sum(1 / r for r in ranks if r is not None) / len(ranks) if ranks else 0.0


def percentile(values: list[float], p: float) -> float:
    return float(np.percentile(values, p))


def _rates(
    answerable: list[float], unanswerable: list[float], threshold: float
) -> dict[str, float]:
    correct = sum(s < threshold for s in unanswerable) / len(unanswerable)
    false = sum(s < threshold for s in answerable) / len(answerable)
    return {"correct_refusal": correct, "false_refusal": false}


def choose_threshold(answerable: list[float], unanswerable: list[float]) -> dict[str, float]:
    """Refuse when the best rerank score is below the threshold that maximises balanced accuracy
    (mean of correct-refusal rate and answer rate). Ties go to the lower threshold."""
    scores = sorted(set(answerable) | set(unanswerable))
    candidates = [scores[0] - 1.0] + [(a + b) / 2 for a, b in itertools.pairwise(scores)]
    best: dict[str, float] | None = None
    for threshold in candidates:
        rates = _rates(answerable, unanswerable, threshold)
        balanced = (rates["correct_refusal"] + 1 - rates["false_refusal"]) / 2
        if best is None or balanced > best["balanced_accuracy"]:
            best = {"threshold": threshold, **rates, "balanced_accuracy": balanced}
    assert best is not None
    return best


def cross_validated_refusal(
    answerable: list[float], unanswerable: list[float], folds: int = 5, seed: int = 0
) -> dict[str, Any]:
    """Held-out refusal rates: pick the threshold on k-1 folds, measure on the remaining fold."""
    rng = random.Random(seed)
    a, u = answerable[:], unanswerable[:]
    rng.shuffle(a)
    rng.shuffle(u)
    refused_u = refused_a = 0
    thresholds = []
    for fold in range(folds):
        train_a = [s for i, s in enumerate(a) if i % folds != fold]
        train_u = [s for i, s in enumerate(u) if i % folds != fold]
        threshold = choose_threshold(train_a, train_u)["threshold"]
        thresholds.append(threshold)
        refused_u += sum(s < threshold for i, s in enumerate(u) if i % folds == fold)
        refused_a += sum(s < threshold for i, s in enumerate(a) if i % folds == fold)
    return {
        "folds": folds,
        "correct_refusal": refused_u / len(u),
        "false_refusal": refused_a / len(a),
        "thresholds": thresholds,
    }
