"""Local LLM-as-judge: a fixed rubric, structured output, and agreement with hand labels."""

import hashlib
import json
from typing import Any

JUDGE_SYSTEM = (
    "You grade answers produced by a document question-answering system. Be strict and literal. "
    "faithful: true only if every factual claim in the answer is supported by the passages "
    "(citation markers like [1] are not claims). correct: true only if the answer states the key "
    "facts of the reference answer without contradicting it; extra supported detail is fine, "
    "missing a key fact is not."
)

VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "faithful": {"type": "boolean"},
        "correct": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": ["faithful", "correct", "reason"],
}


class JudgeError(ValueError):
    """The judge model returned something that is not a verdict."""


def build_judge_messages(
    question: str, passages: list[str], reference: str, answer: str
) -> list[dict[str, str]]:
    body = (
        f"Question:\n{question}\n\nPassages given to the system:\n\n"
        + ("\n\n".join(passages) or "(none)")
        + f"\n\nReference answer:\n{reference}\n\nSystem answer to grade:\n{answer}\n\n"
        "Return JSON with faithful, correct and a one-sentence reason."
    )
    return [{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": body}]


def parse_verdict(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise JudgeError(f"not JSON: {text[:80]!r}") from exc
    if not isinstance(data.get("faithful"), bool) or not isinstance(data.get("correct"), bool):
        raise JudgeError(f"missing boolean fields: {text[:80]!r}")
    return {
        "faithful": data["faithful"],
        "correct": data["correct"],
        "reason": data.get("reason", ""),
    }


def answer_metrics(items: list[dict[str, Any]]) -> dict[str, Any]:
    """faithfulness: share of answered (not refused) questions whose answer the judge found
    supported by the passages. correctness: share of answerable questions answered correctly
    (a refusal counts as wrong). Refusal rates are over unanswerable / answerable questions."""
    answerable = [i for i in items if i["type"] != "unanswerable"]
    unanswerable = [i for i in items if i["type"] == "unanswerable"]
    answered = [i for i in items if not i["refused"] and i["verdict"] is not None]

    def share(part: int, whole: int) -> float:
        return part / whole if whole else 0.0

    return {
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "answered": len(answered),
        "faithfulness": share(sum(i["verdict"]["faithful"] for i in answered), len(answered)),
        "correctness": share(
            sum(1 for i in answerable if not i["refused"] and i["verdict"]["correct"]),
            len(answerable),
        ),
        "correct_refusal": share(sum(i["refused"] for i in unanswerable), len(unanswerable)),
        "false_refusal": share(sum(i["refused"] for i in answerable), len(answerable)),
    }


def answer_sha(answer: str) -> str:
    return hashlib.sha256(answer.encode()).hexdigest()[:16]


def agreement(labels: list[dict[str, Any]], items: list[dict[str, Any]]) -> dict[str, Any]:
    """How often the judge matches the hand labels, using only labels written for the exact
    answer text in this report (labels for since-regenerated answers are ignored)."""
    by_id = {i["id"]: i for i in items}
    pairs = [
        (label, by_id[label["id"]]["verdict"])
        for label in labels
        if label["id"] in by_id
        and by_id[label["id"]]["verdict"] is not None
        and answer_sha(by_id[label["id"]]["answer"]) == label["answer_sha"]
    ]
    n = len(pairs)
    if not n:
        return {"n": 0, "faithful": 0.0, "correct": 0.0, "overall": 0.0}
    faithful = sum(lab["faithful"] == v["faithful"] for lab, v in pairs) / n
    correct = sum(lab["correct"] == v["correct"] for lab, v in pairs) / n
    both = sum(
        lab["faithful"] == v["faithful"] and lab["correct"] == v["correct"] for lab, v in pairs
    )
    return {"n": n, "faithful": faithful, "correct": correct, "overall": both / n}
