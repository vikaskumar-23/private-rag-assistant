"""FastAPI answers requests from several threads, and these objects are shared between them."""

import threading
import time
from types import SimpleNamespace

import pytest

from app.auth.store import AccountStore
from app.rag.embed import EmbeddingCache
from app.rag.pdf import extract_page, extract_pages
from app.rag.retrieve import Reranker
from hosted.remote import WorkerStatus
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


@pytest.fixture
def store(tmp_path):
    store = AccountStore(tmp_path / "accounts.sqlite")
    yield store
    store.close()


def test_each_thread_reads_its_own_account(store):
    ids = [store.create_user(f"u{k}@b.co", "hash")["id"] for k in range(8)]

    def read(k):
        by_id, by_email = store.get(ids[k]), store.by_email(f"u{k}@b.co")
        if by_id is None or by_email is None:
            return "account not found"
        return None if by_id["id"] == by_email["id"] == ids[k] else "another account's row"

    assert from_threads(read) == []


def test_counts_and_deletions_from_threads_do_not_disturb_each_other(store):
    asked = [0] * 8

    def ask_or_delete(k):
        if k % 2:
            user = store.create_user(f"gone{k}@b.co", "hash")
            store.take("questions", {user["id"]: 10**9})
            store.delete(user["id"])
            return "a deleted account is still there" if store.get(user["id"]) else None
        store.take("questions", {f"user{k}": 10**9})
        asked[k] += 1
        return None if store.count(f"user{k}") == asked[k] else "wrong count"

    assert from_threads(ask_or_delete) == []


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


def test_many_open_pages_asking_for_the_worker_start_it_once():
    """Pages poll the status while others start the worker; both change the same fields."""
    starts: list[float] = []

    class ModalTimeout(Exception):
        pass

    ModalTimeout.__name__ = "TimeoutError"

    def get(timeout=None):
        time.sleep(0.001)  # Modal answers over the network
        if time.monotonic() - starts[0] < 0.2:
            raise ModalTimeout
        return "T4"

    def spawn():
        starts.append(time.monotonic())
        time.sleep(0.005)
        return SimpleNamespace(get=get)

    status = WorkerStatus(SimpleNamespace(ping=SimpleNamespace(spawn=spawn)))

    def poll(k):
        status.start()
        return "asleep right after a start" if status.state() == "asleep" else None

    assert from_threads(poll, seconds=0.5) == []
    assert len(starts) == 1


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
