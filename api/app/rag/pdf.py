"""Reading text out of PDFs, in this process or in a child process with time and memory limits.

This module imports only pypdfium2, so the child process starts small.
"""

import json
import re
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pypdfium2 as pdfium

_LINE_HYPHEN = re.compile(r"(\w)-\n(?=[a-z])")
# PDFium is not thread-safe, and page views run in several request threads.
_PDFIUM = threading.Lock()
_UNREADABLE, _TOO_MANY_PAGES = 2, 3  # exit codes of the child process


class PdfError(ValueError):
    """The file could not be read as a PDF."""


class ParseLimitError(ValueError):
    """Parsing broke a limit: too many pages, too slow or too much memory."""


def clean_page(raw: str) -> str:
    # PDFium reports a hyphen at a line break as U+FFFE.
    raw = raw.replace("\ufffe", "-").replace("\r\n", "\n").replace("\r", "\n")
    text = _LINE_HYPHEN.sub(r"\1", raw)
    lines = (" ".join(line.split()) for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


@contextmanager
def _open(path: Path) -> Iterator[pdfium.PdfDocument]:
    with _PDFIUM:
        try:
            pdf = pdfium.PdfDocument(str(path))
        except pdfium.PdfiumError as exc:
            raise PdfError(f"Could not read PDF: {exc}") from exc
        try:
            yield pdf
        finally:
            pdf.close()


def extract_pages(path: Path) -> list[str]:
    """Text of each page, in order (index 0 is page 1). Image-only pages give ''."""
    with _open(path) as pdf:
        return [clean_page(page.get_textpage().get_text_range()) for page in pdf]


def extract_page(path: Path, page: int) -> tuple[str, int]:
    """Text of one page (1-based) and the page count; IndexError if out of range."""
    with _open(path) as pdf:
        if not 1 <= page <= len(pdf):
            raise IndexError(page)
        return clean_page(pdf[page - 1].get_textpage().get_text_range()), len(pdf)


def page_count(path: Path) -> int:
    with _open(path) as pdf:
        return len(pdf)


def extract_pages_limited(
    path: Path, *, max_pages: int, timeout_s: float, memory_mb: int
) -> list[str]:
    """extract_pages in a child process: killed after timeout_s, and on Linux capped at memory_mb
    of address space, so a hostile PDF cannot hang or exhaust the server."""

    def cap_memory() -> None:
        import resource

        limit = memory_mb * 2**20
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))

    try:
        done = subprocess.run(
            [sys.executable, "-m", "app.rag.pdf", str(path), str(max_pages)],
            capture_output=True,
            timeout=timeout_s,
            preexec_fn=None if sys.platform == "win32" else cap_memory,
            cwd=Path(__file__).resolve().parents[2],
        )
    except subprocess.TimeoutExpired as exc:
        raise ParseLimitError(f"reading the PDF took longer than {timeout_s:g} s") from exc
    if done.returncode == 0:
        return json.loads(done.stdout)
    message = done.stderr.decode(errors="replace").strip().splitlines()[-1:] or [""]
    if done.returncode == _UNREADABLE:
        raise PdfError(message[0])
    if done.returncode == _TOO_MANY_PAGES:
        raise ParseLimitError(message[0])
    raise ParseLimitError(f"reading the PDF failed or ran out of memory (limit {memory_mb} MB)")


def _main(path: str, max_pages: str) -> int:
    try:
        count = page_count(Path(path))
        if count > int(max_pages):
            print(f"more than {max_pages} pages", file=sys.stderr)
            return _TOO_MANY_PAGES
        pages = extract_pages(Path(path))
    except PdfError as exc:
        print(exc, file=sys.stderr)
        return _UNREADABLE
    sys.stdout.write(json.dumps(pages))
    return 0


if __name__ == "__main__":
    sys.exit(_main(*sys.argv[1:]))
