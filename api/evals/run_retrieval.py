"""Compare the four retrieval setups on the test set and pick the refusal threshold.

uv run python -m evals.run_retrieval            # full corpus -> reports/retrieval.json
uv run python -m evals.run_retrieval --ci       # small CI subset -> reports/ci_retrieval.json
"""

import argparse
import time
from typing import Any

from app.config import ChunkingSettings, RetrievalSettings, load_settings
from app.rag.retrieve import Reranker, Retriever
from evals.common import (
    build_index,
    eval_embedder,
    load_corpus,
    load_testset,
    make_retriever,
    run_metadata,
    write_report,
)
from evals.metrics import (
    choose_threshold,
    cross_validated_refusal,
    first_hit_rank,
    hit_at_k,
    mrr,
    percentile,
)


def evaluate(retriever: Retriever, questions: list[dict[str, Any]]) -> dict[str, Any]:
    ranks, latencies, top_scores = [], [], []
    for q in questions:
        start = time.perf_counter()
        passages = retriever.retrieve(q["question"], document_ids=None)
        latencies.append((time.perf_counter() - start) * 1000)
        ranks.append(first_hit_rank(passages, q["gold"]))
        top_scores.append(passages[0].rerank_score if passages else None)
    return {"ranks": ranks, "latencies_ms": latencies, "top_scores": top_scores}


def summarise(
    questions: list[dict[str, Any]], ranks: list[int | None], latencies_ms: list[float]
) -> dict[str, Any]:
    by_type: dict[str, dict[str, Any]] = {}
    for kind in sorted({q["type"] for q in questions}):
        kind_ranks = [r for q, r in zip(questions, ranks, strict=True) if q["type"] == kind]
        by_type[kind] = {
            "n": len(kind_ranks),
            "hit_at_5": round(hit_at_k(kind_ranks, 5), 4),
            "mrr": round(mrr(kind_ranks), 4),
        }
    return {
        "hit_at_1": round(hit_at_k(ranks, 1), 4),
        "hit_at_5": round(hit_at_k(ranks, 5), 4),
        "mrr": round(mrr(ranks), 4),
        "latency_ms_p50": round(percentile(latencies_ms, 50), 1),
        "by_type": by_type,
    }


def best_chunking(results: list[dict[str, Any]]) -> str:
    return max(results, key=lambda r: (r["hit_at_5"], r["mrr"]))["chunking"]


def _chunking(base: ChunkingSettings, strategy: str, size: int | None = None, overlap=None):
    update: dict[str, Any] = {"strategy": strategy}
    if size is not None:
        update |= {"size": size, "overlap": overlap}
    return base.model_copy(update=update)


def run_full(cpu: bool) -> None:
    settings = load_settings()
    cfg = settings.eval
    questions = load_testset()
    answerable = [q for q in questions if q["gold"]]
    unanswerable = [q for q in questions if not q["gold"]]
    corpus = load_corpus()
    embedder = eval_embedder(settings, cpu)
    depth_cfg = settings.retrieval.model_copy(update={"top_k": cfg.depth})
    indexes: dict[tuple[str, int, int], Any] = {}

    def index_for(chunking: ChunkingSettings):
        key = (chunking.strategy, chunking.size, chunking.overlap)
        if key not in indexes:
            print(f"indexing corpus with {key} ...", flush=True)
            indexes[key] = build_index(corpus, chunking, embedder)
        return indexes[key]

    def score(chunking: ChunkingSettings, retrieval: RetrievalSettings, reranker=None):
        store, chunks = index_for(chunking)
        result = evaluate(make_retriever(store, chunks, embedder, retrieval, reranker), answerable)
        return result, summarise(answerable, result["ranks"], result["latencies_ms"]), len(chunks)

    # 1. Pick the fixed chunk size first, so the fixed-vs-semantic comparison is fair.
    print("fixed chunk size sweep ...", flush=True)
    vector = depth_cfg.model_copy(update={"mode": "vector", "rerank": False})
    sweep = []
    for size, overlap in cfg.chunk_sizes:
        _, summary, n = score(_chunking(settings.chunking, "fixed", size, overlap), vector)
        sweep.append({"size": size, "overlap": overlap, "chunks": n, **summary})
        print(
            f"  size {size}: hit@5={summary['hit_at_5']:.3f} mrr={summary['mrr']:.3f}", flush=True
        )
    best_size = max(sweep, key=lambda r: (r["hit_at_5"], r["mrr"]))
    chunkings = {
        "fixed": _chunking(settings.chunking, "fixed", best_size["size"], best_size["overlap"]),
        "semantic": _chunking(settings.chunking, "semantic"),
    }

    # 2. The four setups.
    rerankers = {name: Reranker(name) for name in cfg.rerankers}
    results: list[dict[str, Any]] = []
    for setup in cfg.setups:
        strategy = best_chunking(results[:2]) if setup.chunking == "best" else setup.chunking
        retrieval = depth_cfg.model_copy(update={"mode": setup.mode, "rerank": setup.rerank})
        reranker = rerankers[settings.retrieval.reranker_model] if setup.rerank else None
        result, summary, n = score(chunkings[strategy], retrieval, reranker)
        print(
            f"  setup {setup.id}: hit@5={summary['hit_at_5']:.3f} mrr={summary['mrr']:.3f}",
            flush=True,
        )
        results.append(
            {
                "id": setup.id,
                "name": setup.name,
                "chunking": strategy,
                "chunk_size": chunkings[strategy].size if strategy == "fixed" else None,
                "mode": retrieval.mode,
                "reranker": retrieval.reranker_model if retrieval.rerank else None,
                "chunks": n,
                **summary,
                "ranks": dict(zip([q["id"] for q in answerable], result["ranks"], strict=True)),
            }
        )
    best = best_chunking(results[:2])

    # 3. Each candidate reranker on the best chunks + hybrid search, with its refusal threshold.
    print("reranker ablation and refusal thresholds ...", flush=True)
    store, chunks = index_for(chunkings[best])
    ablation, refusal = [], {}
    for name, reranker in rerankers.items():
        retrieval = depth_cfg.model_copy(
            update={"mode": "hybrid", "rerank": True, "reranker_model": name}
        )
        retriever = make_retriever(store, chunks, embedder, retrieval, reranker)
        result = evaluate(retriever, answerable)
        summary = summarise(answerable, result["ranks"], result["latencies_ms"])
        ablation.append({"model": name, **{k: v for k, v in summary.items() if k != "by_type"}})
        scores_a = result["top_scores"]
        scores_u = evaluate(retriever, unanswerable)["top_scores"]
        refusal[name] = {
            "chosen": choose_threshold(scores_a, scores_u),
            "cross_validated": cross_validated_refusal(scores_a, scores_u, folds=5, seed=0),
            "scores": {"answerable": scores_a, "unanswerable": scores_u},
        }
        print(
            f"  {name}: hit@5={summary['hit_at_5']:.3f} mrr={summary['mrr']:.3f} "
            f"threshold={refusal[name]['chosen']['threshold']:.3f}",
            flush=True,
        )

    app = settings.chunking
    default_setup = next(
        (
            r["id"]
            for r in results
            if r["chunking"] == app.strategy
            and (r["chunk_size"] in (None, app.size))
            and r["mode"] == settings.retrieval.mode
            and (r["reranker"] is not None) == settings.retrieval.rerank
        ),
        None,
    )
    corpus_info = {"documents": len(corpus), "pages": sum(len(p) for p in corpus.values())}
    write_report(
        "retrieval",
        {
            **run_metadata(),
            "embed_model": settings.ollama.embed_model,
            "embedding_device": "cpu" if cpu else "default",
            "corpus": corpus_info,
            "questions": len(answerable),
            "depth": cfg.depth,
            "candidates": {
                "vector": settings.retrieval.k_vector,
                "bm25": settings.retrieval.k_bm25,
            },
            "best_fixed_size": {"size": best_size["size"], "overlap": best_size["overlap"]},
            "best_chunking": best,
            "default_setup": default_setup,
            "setups": results,
            "reranker_ablation": ablation,
            "chunk_size_sweep": sweep,
        },
    )
    reranker = settings.retrieval.reranker_model
    write_report(
        "threshold",
        {
            **run_metadata(),
            "reranker": reranker,
            "chunking": best,
            "answerable": len(answerable),
            "unanswerable": len(unanswerable),
            **{k: v for k, v in refusal[reranker].items() if k != "scores"},
            "by_reranker": refusal,
        },
    )
    print(
        f"best fixed size={best_size['size']}; best chunking={best}; "
        f"thresholds={ {k: round(v['chosen']['threshold'], 3) for k, v in refusal.items()} }"
    )


def run_ci(cpu: bool) -> None:
    """The configured app pipeline on the small CI corpus, for the regression gate."""
    settings = load_settings()
    questions = [q for q in load_testset() if q["ci"]]
    corpus = load_corpus(settings.eval.ci_documents)
    embedder = eval_embedder(settings, cpu)
    store, chunks = build_index(corpus, settings.chunking, embedder)
    cfg = settings.retrieval.model_copy(update={"top_k": settings.eval.depth})
    reranker = Reranker(cfg.reranker_model) if cfg.rerank else None
    result = evaluate(make_retriever(store, chunks, embedder, cfg, reranker), questions)
    summary = summarise(questions, result["ranks"], result["latencies_ms"])
    write_report(
        "ci_retrieval",
        {
            **run_metadata(),
            "documents": sorted(corpus),
            "questions": len(questions),
            "pipeline": {
                "chunking": settings.chunking.strategy,
                "mode": cfg.mode,
                "reranker": cfg.reranker_model if cfg.rerank else None,
            },
            **{k: v for k, v in summary.items() if k != "latency_ms_p50"},
        },
    )
    print(f"CI retrieval: hit@5={summary['hit_at_5']:.3f} mrr={summary['mrr']:.3f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ci", action="store_true", help="small CI subset with the app pipeline")
    parser.add_argument("--cpu", action="store_true", help="embed on CPU (num_gpu=0)")
    args = parser.parse_args()
    (run_ci if args.ci else run_full)(args.cpu)


if __name__ == "__main__":
    main()
