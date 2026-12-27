import json
from dataclasses import asdict
from pathlib import Path

import pytest

from app.rag.types import Passage
from evals.fetch_hr import to_questions
from evals.run_hr import (
    ANSWERS,
    APP,
    CHOOSE,
    MIN_GAIN,
    SEARCH,
    TIE,
    Bench,
    Setup,
    answer_setups,
    choose,
    final_report,
    main,
    ndcg,
    paired,
    pick,
    sign_test,
    split,
)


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


def _search(name: str, found: int, ndcg_at_10: float = 0.5) -> dict:
    return {"id": name, "found_top5": found, "ndcg_at_10": ndcg_at_10, "ranks": {}}


def test_another_search_writes_answers_only_with_enough_more_pages() -> None:
    app = _search("app", 90)
    assert answer_setups([app, _search("mxbai-app", 90 + MIN_GAIN - 1)]) == ANSWERS
    joined = answer_setups([app, _search("mxbai-app", 90 + MIN_GAIN)])
    assert [s.id for s in joined] == [*(s.id for s in ANSWERS), "mxbai-app"]
    assert answer_setups([app, _search("app-800", 110)]) == ANSWERS  # already among them


class FakeBench:
    """Answers `correct[id]` questions right, the first ones; finds the page of `found[id]`."""

    def __init__(self, correct: dict[str, int], found: dict[str, int]) -> None:
        self.correct, self.found, self.parts = correct, found, []

    def search(self, s: Setup, questions: list[dict]) -> dict:
        k = self.found.get(s.id, 0)
        ranks = {q["id"]: 5 if i < k else 6 for i, q in enumerate(questions)}
        return {**_search(s.id, k), "ranks": ranks}

    def answers(self, s: Setup, questions: list[dict], part: str) -> dict:
        self.parts.append((s.id, part, len(questions)))
        k = self.correct.get(s.id, 0)
        return {
            "id": s.id,
            "setup": asdict(s),
            "correct": k,
            "mean_chars": 2000 + 1000 * s.neighbours,
            "correct_by_question": {q["id"]: i < k for i, q in enumerate(questions)},
        }


def test_the_winner_is_chosen_once_and_reported_on_the_other_questions() -> None:
    choosing, reporting = split([{"id": f"hr{i:04d}"} for i in range(318)])
    bench = FakeBench({"app": 25, "app-near1": 36, "app-near2": 36 + TIE}, {"app": 90})
    chosen = choose(bench, choosing)
    assert chosen["winner"] == "app-near1"
    assert {(part, n) for _, part, n in bench.parts} == {("choose", CHOOSE)}

    bench = FakeBench({"app": 50, "app-near1": 70}, {"app": 160, "vector": 150, "app-near1": 160})
    report = final_report(bench, reporting, chosen)
    assert bench.parts == [("app", "report", 200), ("app-near1", "report", 200)]
    assert [r["id"] for r in report["search"]] == ["app", "vector", "hybrid", "app-near1"]
    assert report["paired"]["answers: app-near1, app"]["only_first"] == 20
    assert report["paired"]["answers: app-near1, app"]["only_second"] == 0
    assert report["paired"]["search: app, vector"]["only_first"] == 10  # rank 6 is not found


def test_when_the_app_wins_there_is_no_pair_of_answers() -> None:
    questions = [{"id": f"hr{i:04d}"} for i in range(10)]
    bench = FakeBench({"app": 9}, {"app": 9})
    report = final_report(bench, questions, choose(bench, questions))
    assert [a["id"] for a in report["answers"]] == ["app"]
    assert not [name for name in report["paired"] if name.startswith("answers")]


class FakeJudge:
    def chat(self, *_: object, **__: object) -> str:
        return json.dumps({"faithful": True, "correct": True, "reason": "ok"})


class WideRetriever:
    """Finds one passage and widens it only if the setup asks for neighbours."""

    def __init__(self, reach: int) -> None:
        self.reach = reach

    def retrieve(self, *_: object) -> list[Passage]:
        return [_at("a.pdf", 1)]

    def with_neighbours(self, passages: list[Passage]) -> list[Passage]:
        return [Passage("a:1:0", "a.pdf", 1, "text" * (1 + 2 * self.reach), 1.0)]


def _bench(settings, folder: Path, resume: bool, written: list[str], monkeypatch) -> Bench:
    bench = object.__new__(Bench)  # no models, no PDFs
    bench.settings, bench.dir, bench.resume = settings, folder, resume
    bench.client = FakeJudge()
    bench.retriever = lambda s, depth: WideRetriever(s.neighbours)

    def generate(client, model, messages, options) -> dict:
        written.append(model)
        return {"answer": "Twelve [1]."}

    monkeypatch.setattr("evals.run_hr.generate", generate)
    return bench


def test_saved_answers_are_reused_only_when_asked_and_only_with_the_same_settings(
    settings, tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "questions.jsonl").write_text("one", encoding="utf-8")
    questions = [{"id": "hr1", "question": "How many?", "answer": "12"}]
    near = Setup("app-near1", neighbours=1)
    written: list[str] = []

    def run(resume: bool) -> dict:
        bench = _bench(settings, tmp_path, resume, written, monkeypatch)
        return bench.answers(near, questions, "choose")

    first = run(resume=False)
    assert (first["correct"], first["mean_chars"], len(written)) == (1, 12, 1)
    assert run(resume=True) == first and len(written) == 1
    run(resume=False)
    assert len(written) == 2  # a fresh run answers again

    (tmp_path / "questions.jsonl").write_text("two", encoding="utf-8")
    with pytest.raises(SystemExit, match="testset_sha"):
        run(resume=True)
    (tmp_path / "answers_choose_app-near1_meta.json").unlink()
    with pytest.raises(SystemExit, match="which settings"):
        run(resume=True)


def test_a_setup_reaches_the_retriever(settings) -> None:
    bench = object.__new__(Bench)
    bench.settings, bench.client, bench.cache, bench.reranker = settings, None, None, "reranker"
    model = settings.ollama.embed_model
    bench.indexes = {("fixed", 400, 75, model): (None, []), ("fixed", 800, 150, model): (None, [])}
    near = bench.retriever(Setup("app-near2", neighbours=2), depth=5)
    assert (near.cfg.neighbours, near.cfg.top_k, near.overlap, near.reranker) == (
        2,
        5,
        75,
        "reranker",
    )
    plain = bench.retriever(Setup("wide", 800, 150, rerank=False), depth=40)
    assert (plain.cfg.neighbours, plain.cfg.top_k, plain.overlap, plain.reranker) == (
        0,
        40,
        150,
        None,
    )


def test_the_two_parts_run_on_their_own_questions(settings, tmp_path: Path, monkeypatch) -> None:
    questions = [{"id": f"hr{i:04d}"} for i in range(318)]
    bench = FakeBench({"app": 25, "app-near1": 36}, {"app": 90})
    bench.dir = tmp_path
    reports = {}

    def write_report(name: str, data: dict) -> None:
        reports[name] = data
        (tmp_path / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    monkeypatch.setattr("evals.run_hr.REPORTS_DIR", tmp_path)
    monkeypatch.setattr("evals.run_hr.Bench", lambda *_: bench)
    monkeypatch.setattr("evals.run_hr.load_testset", lambda _: questions)
    monkeypatch.setattr("evals.run_hr.write_report", write_report)
    for part in ("choose", "report"):
        monkeypatch.setattr("sys.argv", ["run_hr", part, "--where", "here"])
        main()
    assert reports["hr_choose"]["winner"] == reports["hr_report"]["winner"] == "app-near1"
    assert {(part, n) for _, part, n in bench.parts} == {("choose", CHOOSE), ("report", 200)}
