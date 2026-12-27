import pytest

from app.rag.types import Passage
from evals.fetch_hr import to_questions
from evals.run_hr import ANSWERS, APP, CHOOSE, SEARCH, ndcg, paired, pick, sign_test, split


def _at(doc: str, page: int) -> Passage:
    return Passage(f"{doc}:{page}:0", doc, page, "text", 1.0)


def test_split_is_fixed_and_the_two_parts_share_nothing() -> None:
    questions = [{"id": f"hr{i:04d}"} for i in range(318)]
    choosing, reporting = split(questions)
    assert (len(choosing), len(reporting)) == (CHOOSE, 200)
    assert not {q["id"] for q in choosing} & {q["id"] for q in reporting}
    assert split(list(reversed(questions)))[1][::-1] == reporting


def test_questions_get_pages_counted_from_one_and_the_best_grade() -> None:
    query = {
        "query_id": 7,
        "query": "How many?",
        "answer": "12",
        "language": "english",
        "query_format": "question",
        "query_generator": "human",
    }
    qrels = [
        {"query_id": 7, "corpus_id": 3, "score": 1},
        {"query_id": 7, "corpus_id": 3, "score": 2},
        {"query_id": 7, "corpus_id": 4, "score": 0},
    ]
    [q] = to_questions(
        [query, {**query, "query_id": 8, "language": "french"}], qrels, {3: ("a", 0), 4: ("a", 1)}
    )
    assert q["id"] == "hr0007" and q["written_by"] == "person"
    assert q["gold"] == [{"doc": "a.pdf", "page": 1, "grade": 2}]


def test_ndcg_counts_a_page_once() -> None:
    gold = [{"doc": "a", "page": 1, "grade": 2}, {"doc": "a", "page": 2, "grade": 1}]
    assert ndcg([_at("a", 1), _at("a", 1), _at("a", 2)], gold) == pytest.approx(1.0)
    assert ndcg([_at("b", 1)], gold) == 0
    assert 0 < ndcg([_at("b", 1), _at("a", 1)], gold) < 1


def test_sign_test_and_pairs() -> None:
    assert sign_test(0, 0) == 1.0
    assert sign_test(8, 1) == pytest.approx(0.0390625)
    result = paired({"x": True, "y": False, "z": True}, {"x": False, "y": False, "z": True})
    assert result == {"only_first": 1, "only_second": 0, "p": 1.0}


def test_near_ties_go_to_the_setup_that_sends_less_text() -> None:
    rows = [
        {"id": "short", "correct": 60, "mean_chars": 2000},
        {"id": "wide", "correct": 62, "mean_chars": 7000},
    ]
    assert pick(rows) == "short"
    assert pick([rows[0], {**rows[1], "correct": 63}]) == "wide"


def test_the_app_comes_first_and_ids_are_unique() -> None:
    for setups in (SEARCH, ANSWERS):
        assert setups[0] == APP
        assert len({s.id for s in setups}) == len(setups)
