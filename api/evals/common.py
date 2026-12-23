"""Shared helpers for the evaluation scripts: test set, corpus, index building, reports."""

import json
import platform
import subprocess
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import API_DIR, ChunkingSettings, RetrievalSettings, Settings
from app.rag.embed import Embedder, EmbeddingCache
from app.rag.ingest import extract_pages, make_chunks
from app.rag.llm import OllamaClient
from app.rag.retrieve import Retriever
from app.rag.types import ChunkRecord
from app.rag.vectors import VectorStore

EVALS_DIR = Path(__file__).resolve().parent
CORPUS_DIR = EVALS_DIR / "corpus"
REPORTS_DIR = API_DIR / "reports"


def load_testset() -> list[dict[str, Any]]:
    lines = (EVALS_DIR / "testset.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def load_corpus(documents: Iterable[str] | None = None) -> dict[str, list[str]]:
    wanted = set(documents) if documents is not None else None
    return {
        path.name: extract_pages(path)
        for path in sorted(CORPUS_DIR.glob("*.pdf"))
        if wanted is None or path.name in wanted
    }


def ollama_client(settings: Settings) -> OllamaClient:
    return OllamaClient(settings.ollama.base_url, settings.ollama.timeout_s)


def eval_embedder(settings: Settings, cpu: bool = False) -> Embedder:
    cache = EmbeddingCache(settings.data_dir / "cache" / "eval_embeddings.sqlite")
    options = {"num_gpu": 0} if cpu else None
    return Embedder(ollama_client(settings), settings.ollama.embed_model, cache, options=options)


def build_index(
    pages_by_doc: dict[str, list[str]], chunking: ChunkingSettings, embedder: Embedder
) -> tuple[VectorStore, list[ChunkRecord]]:
    """Chunk and embed every document into a fresh in-memory collection (doc id = file name)."""
    chunks = [
        chunk
        for doc, pages in pages_by_doc.items()
        for chunk in make_chunks(doc, pages, chunking, embed_sentences=embedder.embed_sentences)
    ]
    store = VectorStore(None, f"eval-{uuid.uuid4().hex[:12]}")
    store.add(chunks, embedder.embed_documents([c.text for c in chunks]))
    return store, chunks


def make_retriever(
    store: VectorStore,
    chunks: list[ChunkRecord],
    embedder: Embedder,
    cfg: RetrievalSettings,
    reranker: Any = None,
) -> Retriever:
    retriever = Retriever(store, embedder, cfg, reranker)
    retriever.reload(chunks)
    return retriever


def run_metadata() -> dict[str, Any]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": commit,
        "machine": {"os": platform.platform(terse=True), "cpu": platform.processor()},
    }


def write_report(name: str, data: dict[str, Any]) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"{name}.json"
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    return path
