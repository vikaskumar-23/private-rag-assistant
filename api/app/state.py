"""Long-lived objects shared by all requests, built once at startup."""

import sqlite3
import threading
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app import db, repo
from app.config import API_DIR, Settings
from app.rag.embed import Embedder, EmbeddingCache
from app.rag.llm import OllamaClient
from app.rag.retrieve import Reranker, Retriever
from app.rag.vectors import VectorStore
from app.speech import Transcriber


@dataclass
class AppState:
    settings: Settings
    ollama: Any  # OllamaClient, or a test double with the same methods
    db_path: Path
    embedder: Embedder
    store: VectorStore
    retriever: Retriever
    transcriber: Any
    reports_dir: Path = API_DIR / "reports"
    index_lock: threading.Lock = field(default_factory=threading.Lock)
    process_lock: threading.Lock = field(default_factory=threading.Lock)
    progress: Any = None  # services.ingest.Progress of the last "Process documents" run
    # Chat id -> the event that ends the answer being written there (the Stop button)
    answering: dict[str, threading.Event] = field(default_factory=dict)
    # Called after background indexing changes the vector index; the hosted copy saves then.
    on_change: Any = None

    @classmethod
    def create(
        cls,
        settings: Settings,
        ollama: Any = None,
        reranker: Any = None,
        transcriber: Any = None,
    ) -> "AppState":
        data_dir = settings.data_dir
        for folder in ("uploads/images", "tmp", "models"):
            (data_dir / folder).mkdir(parents=True, exist_ok=True)
        db_path = data_dir / "privaterag.sqlite"
        with closing(db.connect(db_path)) as conn:
            db.init_schema(conn)
        client = ollama or OllamaClient(
            settings.ollama.base_url, settings.ollama.timeout_s, settings.ollama.keep_alive
        )
        gpu = settings.ollama.num_gpu
        embedder = Embedder(
            client,
            settings.ollama.embed_model,
            EmbeddingCache(data_dir / "embedding_cache.sqlite"),
            options=None if gpu is None else {"num_gpu": gpu},
        )
        store = VectorStore(data_dir / "chroma", "chunks")
        if reranker is None and settings.retrieval.rerank:
            reranker = Reranker(settings.retrieval.reranker_model)
        state = cls(
            settings=settings,
            ollama=client,
            db_path=db_path,
            embedder=embedder,
            store=store,
            retriever=Retriever(
                store, embedder, settings.retrieval, reranker, settings.chunking.overlap
            ),
            transcriber=transcriber or Transcriber(settings.whisper, data_dir / "models"),
        )
        from app.services.ingest import Progress

        state.progress = Progress()
        state.reload_index()
        return state

    @property
    def uploads_dir(self) -> Path:
        return self.settings.data_dir / "uploads"

    @property
    def images_dir(self) -> Path:
        return self.uploads_dir / "images"

    @property
    def tmp_dir(self) -> Path:
        return self.settings.data_dir / "tmp"

    def connect(self) -> sqlite3.Connection:
        return db.connect(self.db_path)

    def reload_index(self) -> None:
        with self.index_lock, closing(self.connect()) as conn:
            self.retriever.reload(repo.all_chunks(conn))

    def close(self) -> None:
        """Release files held open, so this state's data folder can be deleted."""
        self.store.close()
        if self.embedder.cache is not None:
            self.embedder.cache.close()
