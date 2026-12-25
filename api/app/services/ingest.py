"""Processing of uploaded documents, started by the "Process documents" button.

Each document goes pages -> chunks -> SQLite + ChromaDB + BM25. Progress is kept in memory so the
page can show the steps; running it again only picks up documents that are new or failed.
"""

import base64
import logging
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from app import repo
from app.rag.ingest import extract_pages, make_chunks
from app.rag.pdf import extract_pages_limited
from app.rag.prompt import DESCRIBE_IMAGE
from app.state import AppState

log = logging.getLogger(__name__)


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


def start_processing(state: AppState) -> list[dict] | None:
    """Claim the documents to process; None if a run is already going."""
    with state.process_lock:
        if state.progress.running:
            return None
        with closing(state.connect()) as conn:
            todo = repo.claim_documents_to_process(conn)
        state.progress = Progress(running=bool(todo), step="read" if todo else "ready")
        state.progress.total = len(todo)
        return todo


def process_documents(state: AppState, todo: list[dict]) -> None:
    progress = state.progress
    try:
        for document in todo:
            progress.current = document["filename"]
            ok = ingest_document(state, document["id"], progress)
            progress.done += 1
            progress.failed += not ok
    finally:
        progress.running, progress.step, progress.current = False, "ready", None
        state.reload_index()
        if state.on_change:
            state.on_change(True)


def ingest_document(state: AppState, document_id: str, progress: Progress | None = None) -> bool:
    progress = progress or Progress()
    with closing(state.connect()) as conn:
        _forget_chunks(state, conn, document_id)  # a failed earlier attempt may have left some
        try:
            path = document_file(state, document_id)
            if path is None:
                raise FileNotFoundError(document_id)
            if path.suffix == ".pdf":
                progress.step = "read"
                accounts = state.settings.accounts
                if accounts.enabled:  # files from strangers: parse in a child with limits
                    pages = extract_pages_limited(
                        path,
                        max_pages=accounts.max_pages,
                        timeout_s=accounts.parse_timeout_s,
                        memory_mb=accounts.parse_memory_mb,
                    )
                else:
                    pages = extract_pages(path)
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
        except Exception:
            # Any failure (unreadable PDF, Ollama down, document deleted meanwhile) must leave
            # the document visibly failed rather than stuck in "processing".
            log.exception("Indexing failed for document %s", document_id)
            _forget_chunks(state, conn, document_id)
            repo.finish_document(conn, document_id, pages=0, status="failed")
            return False


def describe_image(state: AppState, path: Path) -> str:
    """The local vision model writes what the image shows plus its visible text; that is indexed."""
    image = base64.b64encode(path.read_bytes()).decode()
    messages = [{"role": "user", "content": DESCRIBE_IMAGE, "images": [image]}]
    return state.ollama.chat(state.settings.ollama.vision_model, messages).strip()


def document_file(state: AppState, document_id: str) -> Path | None:
    return next(state.uploads_dir.glob(f"{document_id}.*"), None)


def _forget_chunks(state: AppState, conn, document_id: str) -> None:
    state.store.delete_document(document_id)
    conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
