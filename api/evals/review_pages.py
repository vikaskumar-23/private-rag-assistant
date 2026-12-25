"""Builds two click-ready review pages, each one HTML file with everything loaded:

- questions.html: the 78 test questions with the expected answer and the source passage; mark each
  Right, Wrong or ? (Right is preselected). The first two screens (30 questions, spread over the
  question types) are the short path.
- answer-labels.html: 30 answers from the last evaluation with the passages the model saw; mark
  whether each is supported and correct, to check the judge. The judge's verdict is not shown.

Only screens marked "I checked this screen" go into the download, which says "I checked N of M".

    uv run python -m evals.review_pages C:/Users/VK/dev/_review
"""

import html
import json
import re
import sys
from pathlib import Path
from typing import Any

from app.config import load_settings
from app.rag.pdf import extract_page
from evals.common import CORPUS_DIR, read_jsonl
from evals.judge import answer_sha
from evals.label_answers import _items

PER_SCREEN = 15
EVALS_TESTSET = Path(__file__).parent / "testset.jsonl"
TEMPLATE = (Path(__file__).parent / "review_template.html").read_text(encoding="utf-8")
SHORT_PATH = 30
_WORD = re.compile(r"[a-z0-9]+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def best_sentence(page: str, answer: str) -> str:
    """The sentence of `page` sharing the most words with `answer` (the passage to show first)."""
    wanted = set(_WORD.findall(answer.lower()))
    sentences = [s.strip() for s in _SENTENCE.split(page.replace("\n", " ")) if s.strip()]
    return max(sentences, key=lambda s: len(wanted & set(_WORD.findall(s.lower()))), default="")


def short_path_order(rows: list[dict[str, Any]], short: int = SHORT_PATH) -> list[dict[str, Any]]:
    """Rows reordered so the first `short` are spread over the question types in proportion."""
    by_type: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_type.setdefault(row["type"], []).append(row)
    picked: list[dict[str, Any]] = []
    for group in by_type.values():
        k = round(len(group) * short / len(rows))
        picked += [group[round(i * len(group) / k)] for i in range(k)] if k else []
    picked = picked[:short]
    chosen = {r["id"] for r in picked}
    return sorted(picked, key=lambda r: r["id"]) + [r for r in rows if r["id"] not in chosen]


def question_items(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items = []
    for row in short_path_order(rows):
        sources = []
        for gold in row["gold"]:
            page, _ = extract_page(CORPUS_DIR / gold["doc"], gold["page"])
            sources.append(
                {
                    "where": f"{gold['doc']}, page {gold['page']}",
                    "best": best_sentence(page, row["answer"]),
                    "page": page,
                }
            )
        items.append(
            {
                "id": row["id"],
                "type": row["type"],
                "question": row["question"],
                "expected": row["answer"],
                "sources": sources,
            }
        )
    return items


def answer_items(answers: dict[str, dict[str, Any]], count: int = 30) -> list[dict[str, Any]]:
    picked = [a for a in answers.values() if not a["refused"]][:count]
    return [
        {
            "id": a["id"],
            "answer_sha": answer_sha(a["answer"]),
            "question": a["question"],
            "expected": a["reference"],
            "answer": a["answer"],
            "passages": a["passages"],
        }
        for a in picked
    ]


def render(kind: str, title: str, intro: str, items: list[dict[str, Any]]) -> str:
    data = json.dumps(items, ensure_ascii=False).replace("</", "<\\/")
    page = TEMPLATE.replace("__TITLE__", html.escape(title)).replace("__INTRO__", intro)
    page = page.replace("__KIND__", kind).replace("__PER__", str(PER_SCREEN))
    return page.replace("__DATA__", data)


def main(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = read_jsonl(EVALS_TESTSET)
    questions = question_items(rows)
    intro = (
        f"The {len(questions)} test questions were drafted by an AI agent and have not yet been "
        "reviewed by a person. For each one, check that the expected answer is what the source "
        "passage says (for a question marked <b>should be refused</b>, that no document answers "
        "it). <b>Right</b> is preselected: change it only when it is wrong or you are unsure. "
        f"The first two screens ({SHORT_PATH} questions, about 30 minutes) are the short path."
    )
    (out_dir / "questions.html").write_text(
        render("questions", "Check the test questions", intro, questions), encoding="utf-8"
    )
    answers = answer_items(_items())
    intro = (
        f"{len(answers)} answers from the last evaluation, with the passages the model was given. "
        "For each, mark whether every claim is <b>supported</b> by the passages and whether it "
        "gives the key facts of the expected answer (<b>correct</b>). Both are preselected "
        "<b>yes</b>; the automatic judge's verdict is hidden so it cannot sway you. The download "
        "is the labels file: save it as <code>api/evals/judge_labels.jsonl</code>."
    )
    (out_dir / "answer-labels.html").write_text(
        render("labels", "Label 30 answers", intro, answers), encoding="utf-8"
    )
    print(f"wrote {out_dir / 'questions.html'} and {out_dir / 'answer-labels.html'}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else load_settings().data_dir / "review")
