import pytest

from evals.judge import (
    JudgeError,
    agreement,
    answer_metrics,
    answer_sha,
    build_judge_messages,
    parse_verdict,
)


def test_parse_verdict_reads_json() -> None:
    v = parse_verdict('{"faithful": true, "correct": false, "reason": "misses the 8-char rule"}')
    assert v == {"faithful": True, "correct": False, "reason": "misses the 8-char rule"}


def test_parse_verdict_rejects_malformed_output() -> None:
    with pytest.raises(JudgeError):
        parse_verdict("yes it is faithful")
    with pytest.raises(JudgeError):
        parse_verdict('{"faithful": "yes"}')


def test_judge_prompt_contains_question_passages_reference_and_answer() -> None:
    messages = build_judge_messages(
        question="Minimum length?",
        passages=["[1] (doc.pdf, page 25)\nAt least 15 characters."],
        reference="15 characters",
        answer="15 characters [1].",
    )
    text = messages[-1]["content"]
    for part in (
        "Minimum length?",
        "At least 15 characters.",
        "15 characters [1].",
        "15 characters",
    ):
        assert part in text


def _item(kind: str, refused: bool, faithful=None, correct=None) -> dict:
    verdict = None if faithful is None else {"faithful": faithful, "correct": correct}
    return {"type": kind, "refused": refused, "verdict": verdict, "latency_ms": 1000.0}


def test_answer_metrics_definitions() -> None:
    items = [
        _item("fact", refused=False, faithful=True, correct=True),
        _item("fact", refused=False, faithful=False, correct=False),
        _item("table", refused=True),  # false refusal, counts as incorrect
        _item("unanswerable", refused=True),  # correct refusal
        _item("unanswerable", refused=False, faithful=True, correct=False),
    ]
    m = answer_metrics(items)
    assert m["answerable"] == 3 and m["unanswerable"] == 2
    assert m["faithfulness"] == pytest.approx(2 / 3)  # answered: 2 answerable + 1 unanswerable
    assert m["correctness"] == pytest.approx(1 / 3)
    assert m["correct_refusal"] == 0.5
    assert m["false_refusal"] == pytest.approx(1 / 3)


def test_agreement_only_counts_labels_for_the_same_answer_text() -> None:
    items = [
        {"id": "q1", "answer": "A", "verdict": {"faithful": True, "correct": True}},
        {"id": "q2", "answer": "B", "verdict": {"faithful": True, "correct": False}},
        {"id": "q3", "answer": "C changed", "verdict": {"faithful": False, "correct": False}},
    ]
    labels = [
        {"id": "q1", "answer_sha": answer_sha("A"), "faithful": True, "correct": True},
        {"id": "q2", "answer_sha": answer_sha("B"), "faithful": False, "correct": False},
        {"id": "q3", "answer_sha": answer_sha("C"), "faithful": False, "correct": False},
    ]
    result = agreement(labels, items)
    assert result["n"] == 2  # q3's answer changed since it was labelled
    assert result["faithful"] == 0.5 and result["correct"] == 1.0 and result["overall"] == 0.5
