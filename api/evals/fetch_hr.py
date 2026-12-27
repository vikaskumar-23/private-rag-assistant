"""Download the ViDoRe V3 HR set and turn it into this project's question format.

    uv run --with pyarrow --with fsspec --with aiohttp python -m evals.fetch_hr

14 European Commission reports (1,110 pages) and 318 English questions whose pages were judged by
people: https://huggingface.co/datasets/vidore/vidore_v3_hr, CC BY 4.0, paper arXiv 2601.08620.
Nothing of it is stored in this repository. Writes data/eval/hr/{pdfs/, questions.jsonl}.
"""

import json
import urllib.request
from collections import defaultdict
from typing import Any

from app.config import load_settings

REVISION = "0cdf0979f2c5a0fd3e335e6373b9da48a9fe3bc3"
BASE = f"https://huggingface.co/datasets/vidore/vidore_v3_hr/resolve/{REVISION}"


def to_questions(
    queries: list[dict[str, Any]], qrels: list[dict[str, Any]], pages: dict[int, tuple[str, int]]
) -> list[dict[str, Any]]:
    """English questions with their labelled pages. Grade 2: the page holds the whole answer,
    1: a needed part of it. The dataset counts pages from 0, this project from 1."""
    grades: dict[int, dict[int, int]] = defaultdict(dict)
    for r in qrels:
        found = grades[r["query_id"]]
        found[r["corpus_id"]] = max(r["score"], found.get(r["corpus_id"], 0))
    return [
        {
            "id": f"hr{q['query_id']:04d}",
            "type": q["query_format"],
            "written_by": "person" if q["query_generator"] == "human" else "model",
            "question": q["query"],
            "answer": q["answer"],
            "gold": [
                {"doc": f"{pages[c][0]}.pdf", "page": pages[c][1] + 1, "grade": grade}
                for c, grade in sorted(grades[q["query_id"]].items())
                if grade > 0
            ],
        }
        for q in sorted(queries, key=lambda q: q["query_id"])
        if q["language"] == "english"
    ]


def main() -> None:
    import fsspec  # not project dependencies: see the command above
    import pyarrow.parquet as pq

    def table(name: str, columns: list[str] | None = None) -> list[dict[str, Any]]:
        # Reads only the needed columns: the page pictures (440 MB) stay on the server.
        with fsspec.open(f"{BASE}/{name}/test-00000-of-00001.parquet", block_size=2**20) as fh:
            return pq.read_table(fh, columns=columns).to_pylist()

    out = load_settings().data_dir / "eval" / "hr"
    (out / "pdfs").mkdir(parents=True, exist_ok=True)
    pages = {
        r["corpus_id"]: (r["doc_id"], r["page_number_in_doc"])
        for r in table("corpus", ["corpus_id", "doc_id", "page_number_in_doc"])
    }
    for doc in sorted({doc for doc, _ in pages.values()}):
        target = out / "pdfs" / f"{doc}.pdf"
        if not target.exists():
            print(f"downloading {doc}.pdf", flush=True)
            urllib.request.urlretrieve(f"{BASE}/pdfs/{doc}.pdf", target)
    questions = to_questions(
        table("queries"), table("qrels", ["query_id", "corpus_id", "score"]), pages
    )
    (out / "questions.jsonl").write_text(
        "".join(json.dumps(q, ensure_ascii=False) + "\n" for q in questions),
        encoding="utf-8",
        newline="\n",
    )
    print(f"{len(questions)} questions, {len(pages)} pages in {out}")


if __name__ == "__main__":
    main()
