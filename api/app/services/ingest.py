"""Background indexing of one uploaded PDF: pages -> chunks -> SQLite + ChromaDB + BM25."""

import logging
from contextlib import closing
from pathlib import Path

from app import repo
from app.rag.ingest import extract_pages, make_chunks
from app.state import AppState

log = logging.getLogger(__name__)


def ingest_document(state: AppState, document_id: str, path: Path) -> None:
    with closing(state.connect()) as conn:
        try:
            pages = extract_pages(path)
            chunks = make_chunks(
                document_id,
                pages,
                state.settings.chunking,
                embed_sentences=state.embedder.embed_sentences,
            )
            vectors = state.embedder.embed_documents([c.text for c in chunks]) if chunks else []
            repo.insert_chunks(conn, chunks)
            state.store.add(chunks, vectors)
            if repo.get_document(conn, document_id) is None:
                # Deleted while its vectors were being written: do not leave them behind.
                state.store.delete_document(document_id)
                return
            repo.finish_document(conn, document_id, pages=len(pages), status="ready")
        except Exception:
            # Any failure (unreadable PDF, Ollama down, document deleted meanwhile) must leave
            # the document visibly failed rather than stuck in "processing".
            log.exception("Indexing failed for document %s", document_id)
            state.store.delete_document(document_id)
            conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
            repo.finish_document(conn, document_id, pages=0, status="failed")
    state.reload_index()
