"""FastAPI answers requests from several threads, and these objects are shared between them."""

import threading
import time

from app.rag.pdf import extract_page, extract_pages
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


def test_pdf_pages_can_be_read_at_the_same_time(tmp_path):
    texts = [f"This is page {n}" for n in range(1, 5)]
    pdf = make_pdf(tmp_path / "four.pdf", texts)

    def read(k):
        if k == 0:
            return None if extract_pages(pdf) == texts else "wrong pages"
        n = k % 4
        return None if extract_page(pdf, n + 1) == (texts[n], 4) else f"wrong page {n + 1}"

    assert from_threads(read) == []
