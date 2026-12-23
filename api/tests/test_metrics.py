import pytest

from app.rag.types import Passage
from evals.metrics import (
    choose_threshold,
    cross_validated_refusal,
    first_hit_rank,
    hit_at_k,
    mrr,
    percentile,
)


def _p(doc: str, page: int) -> Passage:
    return Passage(f"{doc}:{page}:0", doc, page, "text", 0.0)


def test_first_hit_rank_uses_document_and_page() -> None:
    passages = [_p("a.pdf", 3), _p("b.pdf", 2), _p("a.pdf", 2)]
    assert first_hit_rank(passages, [{"doc": "a.pdf", "page": 2}]) == 3
    assert first_hit_rank(passages, [{"doc": "b.pdf", "page": 2}, {"doc": "a.pdf", "page": 3}]) == 1
    assert first_hit_rank(passages, [{"doc": "c.pdf", "page": 1}]) is None


def test_hit_at_k_and_mrr() -> None:
    ranks = [1, 3, None, 6]
    assert hit_at_k(ranks, 1) == 0.25
    assert hit_at_k(ranks, 5) == 0.5
    assert mrr(ranks) == pytest.approx((1 + 1 / 3 + 0 + 1 / 6) / 4)
    assert hit_at_k([], 5) == 0.0


def test_percentile_interpolates() -> None:
    assert percentile([10, 20, 30, 40], 50) == 25
    assert percentile([5], 95) == 5


def test_choose_threshold_maximises_balanced_accuracy() -> None:
    answerable = [3.0, 2.5, 2.0, -4.0]  # one answerable question retrieves badly
    unanswerable = [-5.0, -3.0, -2.0]
    result = choose_threshold(answerable, unanswerable)
    assert -2.0 < result["threshold"] <= 2.0
    assert result["correct_refusal"] == 1.0
    assert result["false_refusal"] == 0.25


def test_choose_threshold_sits_between_the_classes() -> None:
    result = choose_threshold([5.0, 6.0], [1.0, 2.0])
    assert result["threshold"] == pytest.approx(3.5)


def test_cross_validated_refusal_reports_held_out_rates() -> None:
    answerable = [float(x) for x in range(5, 25)]
    unanswerable = [float(x) for x in range(-10, 0)]
    result = cross_validated_refusal(answerable, unanswerable, folds=5, seed=0)
    assert result["correct_refusal"] == 1.0 and result["false_refusal"] == 0.0
    assert result["folds"] == 5
