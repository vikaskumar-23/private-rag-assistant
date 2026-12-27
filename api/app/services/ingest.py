"""Processing of uploaded documents, started by the "Process documents" button.

Each document goes pages -> chunks -> SQLite + ChromaDB + BM25. Progress is kept in memory so the
page can show the steps; running it again only picks up documents that are new or failed.
"""

import base64
import logging
import threading
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from app import repo
from app.rag.ingest import extract_pages, make_chunks
from app.rag.llm import OllamaError, model_options
from app.rag.pdf import ParseLimitError, PdfError, extract_pages_limited
from app.rag.prompt import DESCRIBE_IMAGE
from app.state import AppState

log = logging.getLogger(__name__)

# (database file, document id) of every document this process is processing now. A document
# marked "processing" but missing here was left by a process that stopped, and is claimed again.
RUNNING: set[tuple[str, str]] = set()
_RUNNING_LOCK = threading.Lock()

DESCRIPTION_TOKENS = 4096  # a full page of small print takes about 2,000


@dataclass
class Progress:
    running: bool = False
    step: str = "idle"  # idle | read | describe | split | embed | ready
    current: str | None = None
    done: int = 0
    total: int = 0
    pages: int = 0
    chunks: int = 0
    failed: int = 0
    error: str | None = None  # why the last failed document failed


def start_processing(state: AppState) -> list[dict] | None:
    """Claim the documents to process; None if a run is already going."""
    with state.process_lock:
        if state.progress.running:
            return None
        db = str(state.db_path)
        with _RUNNING_LOCK, closing(state.connect()) as conn:
            running = frozenset(doc for path, doc in RUNNING if path == db)
            todo = repo.claim_documents_to_process(conn, running)
            RUNNING.update((db, d["id"]) for d in todo)
        state.progress = Progress(running=bool(todo), step="read" if todo else "ready")
        state.progress.total = len(todo)
        return todo


def process_documents(state: AppState, todo: list[dict]) -> None:
    progress = state.progress
    db = str(state.db_path)
    try:
        for document in todo:
            progress.current = document["filename"]
            try:
                ok = ingest_document(state, document["id"], progress)
            except Exception:  # even marking it failed failed: it is claimed again next run
                log.exception("Could not record the result for document %s", document["id"])
                ok = False
            progress.done += 1
            progress.failed += not ok
            with _RUNNING_LOCK:
                RUNNING.discard((db, document["id"]))
    finally:
        with _RUNNING_LOCK:
            RUNNING.difference_update((db, d["id"]) for d in todo)
        progress.running, progress.step, progress.current = False, "ready", None
        state.reload_index()
        if state.on_change:
            state.on_change(True)


def ingest_document(state: AppState, document_id: str, progress: Progress | None = None) -> bool:
    progress = progress or Progress()
    with closing(state.connect()) as conn:
        try:
            _forget_chunks(state, conn, document_id)  # a failed earlier attempt may have left some
            path = document_file(state, document_id)
            if path is None:
                raise FileNotFoundError(document_id)
            if path.suffix == ".pdf":
                progress.step = "read"
                pages = read_pages(state, path)
            else:
                progress.step = "describe"
                pages = [describe_image(state, path)]
            progress.step = "split"
            chunks = make_chunks(
                document_id,
                pages,
                state.settings.chunking,
                embed_sentences=state.embedder.embed_sentences,
            )
            progress.step = "embed"
            vectors = state.embedder.embed_documents([c.text for c in chunks]) if chunks else []
            repo.insert_chunks(conn, chunks)
            state.store.add(chunks, vectors)
            if repo.get_document(conn, document_id) is None:
                # Deleted while its vectors were being written: do not leave them behind.
                state.store.delete_document(document_id)
                return False
            repo.finish_document(conn, document_id, pages=len(pages), status="ready")
            progress.pages += len(pages)
            progress.chunks += len(chunks)
            return True
        except Exception as exc:
            # Any failure (unreadable PDF, Ollama down, document deleted meanwhile) must leave
            # the document visibly failed rather than stuck in "processing".
            log.exception("Indexing failed for document %s", document_id)
            known = isinstance(exc, OllamaError | PdfError | ParseLimitError)
            progress.error = str(exc) if known else None
            try:
                _forget_chunks(state, conn, document_id)
            except Exception:  # the next attempt forgets them first anyway
                log.exception("Could not remove the chunks of document %s", document_id)
            repo.finish_document(conn, document_id, pages=0, status="failed")
            return False


def read_pages(state: AppState, path: Path) -> list[str]:
    accounts = state.settings.accounts
    if not accounts.enabled:
        return extract_pages(path)
    # Files from strangers: parse in a child process with limits.
    return extract_pages_limited(
        path,
        max_pages=accounts.max_pages,
        timeout_s=accounts.parse_timeout_s,
        memory_mb=accounts.parse_memory_mb,
    )


def describe_image(state: AppState, path: Path) -> str:
    """The local vision model writes what the image shows plus its visible text; that is indexed."""
    image = base64.b64encode(path.read_bytes()).decode()
    messages = [{"role": "user", "content": DESCRIBE_IMAGE, "images": [image]}]
    options = model_options(state.settings, DESCRIPTION_TOKENS)
    return state.ollama.chat(state.settings.ollama.vision_model, messages, options=options).strip()


def document_file(state: AppState, document_id: str) -> Path | None:
    return next(state.uploads_dir.glob(f"{document_id}.*"), None)


def _forget_chunks(state: AppState, conn, document_id: str) -> None:
    state.store.delete_document(document_id)
    conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
