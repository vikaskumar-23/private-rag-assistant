"""More retrieval comparisons on the same 63 answerable questions: quality only, no timings.

    uv run python -m evals.run_extra --where "college GPU server"

Adds keyword-only search, vector search with re-ranking but no keywords, recursive chunking and a
second embedding model, next to the app's own pipeline re-run on the same machine so every row
is comparable. Writes reports/extra_comparisons.json. The chosen setup changes only for a clear
gain, and all choices are made on these same questions.
"""

import argparse
from dataclasses import dataclass
from typing import Any

from app.config import ChunkingSettings, RetrievalSettings, Settings, load_settings
from app.rag.embed import Embedder, EmbeddingCache
from app.rag.retrieve import Reranker
from evals.common import (
    EVALS_DIR,
    append_jsonl,
    build_index,
    load_corpus,
    load_testset,
    make_retriever,
    ollama_client,
    read_jsonl,
    run_metadata,
    write_report,
)
from evals.run_retrieval import evaluate, summarise


@dataclass(frozen=True)
class Variant:
    id: str
    name: str
    chunking: str  # fixed | recursive
    mode: str  # vector | hybrid | keyword
    rerank: bool
    embed_model: str | None = None  # None = the app's embedding model


VARIANTS = [
    Variant("app", "Fixed chunks + hybrid + re-rank (the app)", "fixed", "hybrid", True),
    Variant("vector", "Fixed chunks + vector", "fixed", "vector", False),
    Variant("hybrid", "Fixed chunks + hybrid", "fixed", "hybrid", False),
    Variant("keyword", "Keywords only (BM25)", "fixed", "keyword", False),
    Variant("vector-rerank", "Vector + re-rank, no keywords", "fixed", "vector", True),
    Variant("recursive-vector", "Recursive chunks + vector", "recursive", "vector", False),
    Variant("recursive-app", "Recursive chunks + hybrid + re-rank", "recursive", "hybrid", True),
    Variant(
        "mxbai-vector", "mxbai-embed-large + vector", "fixed", "vector", False, "mxbai-embed-large"
    ),
    Variant(
        "mxbai-app",
        "mxbai-embed-large + hybrid + re-rank",
        "fixed",
        "hybrid",
        True,
        "mxbai-embed-large",
    ),
]


def variant_settings(
    settings: Settings, v: Variant, depth: int
) -> tuple[ChunkingSettings, RetrievalSettings, str]:
    """Same chunk size, candidates and re-ranker as the app; only the variant's choices differ."""
    chunking = settings.chunking.model_copy(update={"strategy": v.chunking})
    retrieval = settings.retrieval.model_copy(
        update={"mode": v.mode, "rerank": v.rerank, "top_k": depth}
    )
    return chunking, retrieval, v.embed_model or settings.ollama.embed_model


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--device",
        default="cpu",
        help="where the re-ranker runs; cuda needs a CUDA build of PyTorch (this project pins CPU)",
    )
    parser.add_argument("--where", required=True, help="the machine, for the report")
    parser.add_argument("--only", nargs="*", help="variant ids to run (default: all)")
    parser.add_argument("--resume", action="store_true", help="keep variants already measured")
    parser.add_argument(
        "--questions",
        default="testset.jsonl",
        help="question file in evals/ (testset_reworded.jsonl)",
    )
    args = parser.parse_args()
    settings = load_settings()
    answerable = [q for q in load_testset(EVALS_DIR / args.questions) if q["gold"]]
    report_name = "extra_comparisons" if args.questions == "testset.jsonl" else "extra_reworded"
    corpus = load_corpus()
    cache = EmbeddingCache(settings.data_dir / "cache" / "eval_embeddings.sqlite")
    client = ollama_client(settings)
    reranker = Reranker(settings.retrieval.reranker_model, args.device)
    indexes: dict[tuple[str, str], Any] = {}
    partial = settings.data_dir / "eval" / f"{report_name}_partial.jsonl"
    partial.parent.mkdir(parents=True, exist_ok=True)
    if not args.resume:
        partial.unlink(missing_ok=True)
    done = {r["id"]: r for r in read_jsonl(partial)}
    rows = []
    for v in VARIANTS:
        if args.only and v.id not in args.only:
            continue
        if v.id in done:
            rows.append(done[v.id])
            continue
        chunking, retrieval, model = variant_settings(settings, v, settings.eval.depth)
        embedder = Embedder(client, model, cache)
        key = (v.chunking, model)
        if key not in indexes:
            print(f"indexing with {key} ...", flush=True)
            indexes[key] = build_index(corpus, chunking, embedder)
        store, chunks = indexes[key]
        retriever = make_retriever(
            store, chunks, embedder, retrieval, reranker if v.rerank else None
        )
        result = evaluate(retriever, answerable)
        summary = summarise(answerable, result["ranks"], result["latencies_ms"])
        summary.pop("latency_ms_p50")  # timings from another machine are not comparable
        hits = sum(1 for r in result["ranks"] if r is not None and r <= 5)
        print(f"  {v.id}: {hits} of {len(answerable)} hit@5, mrr={summary['mrr']:.3f}", flush=True)
        row = {
            "id": v.id,
            "name": v.name,
            "chunking": v.chunking,
            "mode": v.mode,
            "reranker": retrieval.reranker_model if v.rerank else None,
            "embed_model": model,
            "chunks": len(chunks),
            "hits_at_5": hits,
            **summary,
            "ranks": dict(zip([q["id"] for q in answerable], result["ranks"], strict=True)),
        }
        rows.append(row)
        append_jsonl(partial, row)  # a stopped run resumes from here with --resume
    write_report(
        report_name,
        {
            **run_metadata(),
            "where": args.where,
            "note": "Quality only. Timings are not reported because this ran on another machine.",
            "questions": len(answerable),
            "question_file": args.questions,
            "chunk_size": {"size": settings.chunking.size, "overlap": settings.chunking.overlap},
            "variants": rows,
        },
    )


if __name__ == "__main__":
    main()
