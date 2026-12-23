"""Shared helpers for the evaluation scripts: test set, corpus, index building, reports."""

import json
import platform
import subprocess
import time
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import API_DIR, ChunkingSettings, RetrievalSettings, Settings
from app.rag.embed import Embedder, EmbeddingCache
from app.rag.ingest import extract_pages, make_chunks
from app.rag.llm import OllamaClient
from app.rag.retrieve import Reranker, Retriever
from app.rag.types import ChunkRecord, Passage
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


def chat_options(settings: Settings, max_tokens: int | None = None) -> dict[str, Any]:
    """The same generation options the app uses (fixed seed, so reruns are comparable)."""
    options: dict[str, Any] = {
        "temperature": settings.chat.temperature,
        "num_ctx": settings.chat.num_ctx,
        "num_predict": max_tokens or settings.chat.max_tokens,
        "seed": settings.chat.seed,
    }
    if settings.ollama.num_gpu is not None:
        options["num_gpu"] = settings.ollama.num_gpu
    return options


def judge_options(settings: Settings) -> dict[str, Any]:
    options: dict[str, Any] = {"temperature": 0, "seed": settings.chat.seed}
    if settings.ollama.num_gpu is not None:
        options["num_gpu"] = settings.ollama.num_gpu
    return options


def generate(
    client: OllamaClient, model: str, messages: list[dict[str, Any]], options: dict[str, Any]
) -> dict[str, Any]:
    """Stream one answer; time to first token and total time are measured here, in the client."""
    start = time.perf_counter()
    first: float | None = None
    parts: list[str] = []
    stats: dict[str, int] = {}
    for part in client.chat_stream(model, messages, options=options):
        if part.content:
            first = first or time.perf_counter()
            parts.append(part.content)
        if part.done:
            stats = part.stats or {}
    end = time.perf_counter()
    return {
        "answer": "".join(parts),
        "ttft_ms": ((first or end) - start) * 1000,
        "total_ms": (end - start) * 1000,
        "stats": stats,
    }


def app_retriever(settings: Settings, embedder: Embedder) -> Retriever:
    """The retrieval pipeline exactly as configured for the app, over the whole corpus."""
    store, chunks = build_index(load_corpus(), settings.chunking, embedder)
    cfg = settings.retrieval
    reranker = Reranker(cfg.reranker_model) if cfg.rerank else None
    return make_retriever(store, chunks, embedder, cfg, reranker)


def passage_texts(passages: list[Passage]) -> list[str]:
    return [f"[{n}] ({p.document_id}, page {p.page})\n{p.text}" for n, p in enumerate(passages, 1)]
