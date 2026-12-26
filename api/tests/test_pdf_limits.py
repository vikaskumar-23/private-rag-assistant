"""PDF parsing in a child process with a time limit and, on Linux, a memory limit."""

import sys
from pathlib import Path

import pytest

from app.rag.pdf import ParseLimitError, PdfError, extract_pages, extract_pages_limited
from tests.pdfs import make_pdf


def test_limited_parse_gives_the_same_pages(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "a.pdf", ["Alpha page text.", "", "Gamma page text."])
    pages = extract_pages_limited(pdf, max_pages=10, timeout_s=60, memory_mb=1024)
    assert pages == extract_pages(pdf)


def test_limited_parse_refuses_too_many_pages(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "two.pdf", ["one", "two"])
    with pytest.raises(ParseLimitError, match="more than 1 pages"):
        extract_pages_limited(pdf, max_pages=1, timeout_s=60, memory_mb=1024)


def test_limited_parse_reports_an_unreadable_file(tmp_path: Path) -> None:
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf at all")
    with pytest.raises(PdfError, match="Could not read PDF"):
        extract_pages_limited(bad, max_pages=10, timeout_s=60, memory_mb=1024)


def test_a_slow_parse_is_stopped(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "a.pdf", ["text"])
    # Starting Python alone takes longer than 1 ms, so the child is killed at the limit.
    with pytest.raises(ParseLimitError, match="took longer than"):
        extract_pages_limited(pdf, max_pages=10, timeout_s=0.001, memory_mb=1024)


@pytest.mark.skipif(sys.platform == "win32", reason="memory limits need Linux")
def test_a_parse_over_the_memory_limit_is_stopped(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "a.pdf", ["text"])
    with pytest.raises(ParseLimitError, match="memory"):
        extract_pages_limited(pdf, max_pages=10, timeout_s=60, memory_mb=20)
