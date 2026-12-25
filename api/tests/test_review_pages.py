import json
from collections import Counter

from evals.review_pages import EVALS_TESTSET, best_sentence, render, short_path_order


def test_the_best_sentence_is_the_one_sharing_most_words():
    page = "Intro text here. Passwords must be at least 15 characters long. Other rules follow."
    assert best_sentence(page, "at least 15 characters") == (
        "Passwords must be at least 15 characters long."
    )


def test_the_short_path_is_30_questions_spread_over_the_types():
    rows = [json.loads(line) for line in EVALS_TESTSET.read_text(encoding="utf-8").splitlines()]
    ordered = short_path_order(rows)
    assert sorted(r["id"] for r in ordered) == sorted(r["id"] for r in rows)
    first = Counter(r["type"] for r in ordered[:30])
    assert sum(first.values()) == 30 and set(first) == {r["type"] for r in rows}


def test_the_page_embeds_the_items_safely():
    page = render("questions", "T", "intro", [{"id": "q1", "question": "</script><b>"}])
    data = page.split("ITEMS = ", 1)[1].split(", PER = ", 1)[0]
    assert "</script>" not in data and json.loads(data.replace("<\\/", "</"))[0]["id"] == "q1"
