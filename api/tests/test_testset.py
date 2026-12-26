"""The committed test set must stay well-formed: every gold page has to exist in the corpus."""

import json
from pathlib import Path

import pypdfium2 as pdfium

EVALS = Path(__file__).resolve().parent.parent / "evals"
TYPES = {"fact", "exact", "table", "multi", "unanswerable"}


def _rows() -> list[dict]:
    lines = (EVALS / "testset.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _page_counts() -> dict[str, int]:
    counts = {}
    for path in (EVALS / "corpus").glob("*.pdf"):
        pdf = pdfium.PdfDocument(path)
        counts[path.name] = len(pdf)
        pdf.close()
    return counts


def test_size_and_mix() -> None:
    rows = _rows()
    unanswerable = [r for r in rows if r["type"] == "unanswerable"]
    assert 50 <= len(rows) <= 100
    assert 12 <= len(unanswerable) <= 18
    assert len({r["id"] for r in rows}) == len(rows)
    assert {r["type"] for r in rows} == TYPES


def test_gold_pages_exist_in_corpus() -> None:
    counts = _page_counts()
    for row in _rows():
        if row["type"] == "unanswerable":
            assert row["gold"] == [] and row["answer"] is None, row["id"]
            continue
        assert row["answer"] and row["gold"], row["id"]
        for gold in row["gold"]:
            assert 1 <= gold["page"] <= counts[gold["doc"]], row["id"]


def test_corpus_size_matches_spec() -> None:
    counts = _page_counts()
    assert 5 <= len(counts) <= 10
    assert 200 <= sum(counts.values()) <= 500


def test_ci_subset_only_uses_its_documents() -> None:
    ci = [r for r in _rows() if r["ci"]]
    assert len(ci) >= 15
    docs = {g["doc"] for r in ci for g in r["gold"]}
    assert docs == {"nist-csf-2.0.pdf", "postgresql-17-backup-and-restore.pdf"}


def test_reworded_questions_keep_the_same_ids_answers_and_pages() -> None:
    import json
    from pathlib import Path

    folder = Path(__file__).parent.parent / "evals"
    original = {
        q["id"]: q
        for q in map(json.loads, (folder / "testset.jsonl").open(encoding="utf-8"))
        if q["gold"]
    }
    reworded = [
        json.loads(line) for line in (folder / "testset_reworded.jsonl").open(encoding="utf-8")
    ]
    assert sorted(q["id"] for q in reworded) == sorted(original)
    for q in reworded:
        assert q["gold"] == original[q["id"]]["gold"] and q["answer"] == original[q["id"]]["answer"]
        assert q["question"] != original[q["id"]]["question"]
