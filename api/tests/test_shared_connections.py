"""FastAPI answers requests from several threads, and these objects are shared between them."""

import threading
import time

from app.rag.embed import EmbeddingCache
from app.rag.pdf import extract_page, extract_pages
from app.rag.retrieve import Reranker
from tests.pdfs import make_pdf


def from_threads(work, count=8, seconds=1.0):
    """Run work(k) in a loop on `count` threads; returns every problem it reports or raises."""
    problems: list[str] = []
    stop = time.monotonic() + seconds

    def loop(k):
        while time.monotonic() < stop and len(problems) < 20:
            try:
                if problem := work(k):
                    problems.append(problem)
            except Exception as exc:
                problems.append(repr(exc))

    threads = [threading.Thread(target=loop, args=(k,)) for k in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return problems


def test_each_thread_gets_the_vectors_it_asked_for(tmp_path):
    cache = EmbeddingCache(tmp_path / "vectors.sqlite")
    keys = [[f"{k}-{i}" for i in range(20)] for k in range(8)]
    wanted = [{key: [float(k), float(i)] for i, key in enumerate(keys[k])} for k in range(8)]
    for vectors in wanted:
        cache.put_many(vectors)

    def read_and_write(k):
        cache.put_many(wanted[k])
        return None if cache.get_many(keys[k]) == wanted[k] else "wrong or missing vectors"

    problems = from_threads(read_and_write)
    cache.close()
    assert problems == []


def test_the_reranker_scores_one_request_at_a_time():
    """Its tokenizer keeps per-call settings, so two calls must not overlap."""
    inside: list[int] = []

    class Model:
        def predict(self, pairs):
            inside.append(1)
            overlapping = len(inside) > 1
            time.sleep(0.001)
            inside.pop()
            assert not overlapping, "two calls at once"
            return [0.0 for _ in pairs]

    reranker = Reranker("unused")
    reranker._model = Model()
    assert from_threads(lambda k: reranker.score("q", ["a"]) != [0.0], seconds=0.2) == []


def test_pdf_pages_can_be_read_at_the_same_time(tmp_path):
    texts = [f"This is page {n}" for n in range(1, 5)]
    pdf = make_pdf(tmp_path / "four.pdf", texts)

    def read(k):
        if k == 0:
            return None if extract_pages(pdf) == texts else "wrong pages"
        n = k % 4
        return None if extract_page(pdf, n + 1) == (texts[n], 4) else f"wrong page {n + 1}"

    assert from_threads(read) == []
