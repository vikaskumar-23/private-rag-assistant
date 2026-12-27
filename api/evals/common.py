"""Shared helpers for the evaluation scripts: test set, corpus, index building, reports."""

import hashlib
import json
import os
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


def load_testset(path: Path | None = None) -> list[dict[str, Any]]:
    lines = (path or EVALS_DIR / "testset.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def testset_sha(path: Path | None = None) -> str:
    return hashlib.sha256((path or EVALS_DIR / "testset.jsonl").read_bytes()).hexdigest()[:16]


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
    overlap: int = 0,
) -> Retriever:
    retriever = Retriever(store, embedder, cfg, reranker, overlap)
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


def machine_load() -> dict[str, Any]:
    """CPU and GPU use right now, recorded next to every timing (call it before loading models)."""
    load: dict[str, Any] = {"cpu_percent": None}
    try:
        if platform.system() == "Windows":
            out = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    # Sampled for 5 s after PowerShell has started, excluding its own start-up.
                    "(Get-Counter '\\Processor(_Total)\\% Processor Time' -SampleInterval 1"
                    " -MaxSamples 5).CounterSamples | Measure-Object CookedValue -Average"
                    " | ForEach-Object { [math]::Round($_.Average, 1) }",
                ],
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            ).stdout.strip()
            load["cpu_percent"] = float(out)
        else:
            load["cpu_percent"] = round(os.getloadavg()[0] / (os.cpu_count() or 1) * 100, 1)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    load.update(gpu_state())
    return load


GPU_FIELDS = {
    "gpu_percent": "utilization.gpu",
    "gpu_memory_used_mib": "memory.used",
    "gpu_temperature_c": "temperature.gpu",
    "gpu_sm_clock_mhz": "clocks.sm",
}


def gpu_state() -> dict[str, float | None]:
    """GPU use, temperature and clock: a hot laptop GPU throttles its clock and halves tokens/s."""
    try:
        out = subprocess.run(
            [
                "nvidia-smi",
                f"--query-gpu={','.join(GPU_FIELDS.values())}",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout.splitlines()[0]
        return dict(zip(GPU_FIELDS, (float(v) for v in out.split(",")), strict=True))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return dict.fromkeys(GPU_FIELDS)


def wait_for_cool_gpu(max_c: float = 80.0, timeout_s: float = 900.0) -> bool:
    """Wait (models unloaded) until the GPU is at or below max_c, so timed blocks start equal.

    Returns False if it was still hotter after timeout_s, so the report can say so. Under load
    this laptop's GPU throttles at about 87 C.
    """
    deadline = time.monotonic() + timeout_s
    while (temp := gpu_state()["gpu_temperature_c"]) is not None and temp > max_c:
        if time.monotonic() > deadline:
            break
        print(f"GPU at {temp:.0f} C, waiting to cool below {max_c:.0f} C", flush=True)
        time.sleep(15)
    return temp is None or temp <= max_c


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
    return make_retriever(store, chunks, embedder, cfg, reranker, settings.chunking.overlap)


def passage_texts(passages: list[Passage]) -> list[str]:
    return [f"[{n}] ({p.document_id}, page {p.page})\n{p.text}" for n, p in enumerate(passages, 1)]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Checkpoint records; a half-written last line (process killed mid-write) is ignored."""
    if not path.exists():
        return []
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    records = []
    for i, line in enumerate(lines):
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            if i != len(lines) - 1:
                raise
    return records


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def guard_checkpoint(work: Path, name: str, meta: dict[str, Any], resume: bool) -> dict[str, Any]:
    """A fresh run records its settings; --resume refuses checkpoints made with other settings,
    so a report can never mix runs. Returns the saved settings (with the commit it started at)."""
    path = work / f"{name}_meta.json"
    if resume and path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        changed = sorted(
            k
            for k in meta.keys() | saved.keys() - {"started_commit"}
            if saved.get(k) != meta.get(k)
        )
        if changed:
            raise SystemExit(
                f"The checkpoint in {work} used different settings ({', '.join(changed)}). "
                "Run again without --resume to start over."
            )
        return saved
    saved = {**meta, "started_commit": run_metadata()["git_commit"]}
    work.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    return saved
