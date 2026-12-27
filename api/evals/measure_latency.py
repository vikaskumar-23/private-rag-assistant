"""End-to-end latency of the real answer path: retrieve + rerank, then stream the answer.

    uv run python -m evals.measure_latency [--limit N]

Runs every test question (answerable and unanswerable) the way the app does: hybrid retrieval,
cross-encoder rerank, the refusal threshold, then the chat model with the app's options. Questions
refused by the threshold never reach the model, as in the app. One warm-up question loads every
model first. Set PRAG_NUM_GPU=0 to measure the CPU-only path instead.
"""

import argparse
import time
from typing import Any

from app.config import load_settings
from app.rag.llm import chat_options
from app.rag.prompt import build_messages
from app.rag.retrieve import should_refuse
from evals.benchmark_models import gpu_name, gpu_share
from evals.common import (
    app_retriever,
    eval_embedder,
    generate,
    load_testset,
    machine_load,
    ollama_client,
    run_metadata,
    wait_for_cool_gpu,
    write_report,
)
from evals.metrics import percentile


class TimedReranker:
    """Wraps the reranker so its share of retrieval time can be reported on its own."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.last_ms = 0.0

    def score(self, query: str, texts: list[str]) -> list[float]:
        start = time.perf_counter()
        scores = self.inner.score(query, texts)
        self.last_ms = (time.perf_counter() - start) * 1000
        return scores


def summary(values: list[float]) -> dict[str, float]:
    return (
        {"p50": round(percentile(values, 50)), "p95": round(percentile(values, 95))}
        if values
        else {}
    )


def main() -> None:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="only the first N questions")
    args = parser.parse_args()

    cooled = wait_for_cool_gpu()
    load_before = machine_load()
    client = ollama_client(settings)
    model = settings.eval.answer_model
    retriever = app_retriever(settings, eval_embedder(settings))
    retriever.reranker = reranker = TimedReranker(retriever.reranker)
    options = chat_options(settings)
    questions = sorted(load_testset(), key=lambda q: q["id"])[: args.limit]

    def answer(question: str) -> dict[str, Any]:
        reranker.last_ms = 0.0  # stays 0 when there is nothing to rerank
        start = time.perf_counter()
        passages = retriever.retrieve(question, document_ids=None)
        retrieve_ms = (time.perf_counter() - start) * 1000
        row: dict[str, Any] = {"retrieve_ms": retrieve_ms, "rerank_ms": reranker.last_ms}
        if should_refuse(passages, settings.retrieval.refusal_threshold):
            return {**row, "refused_before_model": True, "total_ms": retrieve_ms}
        passages = retriever.with_neighbours(passages)
        result = generate(client, model, build_messages(question, [], passages), options)
        stats = result["stats"]
        return {
            **row,
            "refused_before_model": False,
            "first_token_ms": retrieve_ms + result["ttft_ms"],
            "generation_ms": result["total_ms"],
            "total_ms": retrieve_ms + result["total_ms"],
            "tokens": stats.get("eval_count", 0),
            "tokens_per_s": stats["eval_count"] / stats["eval_duration"] * 1e9
            if stats.get("eval_duration")
            else None,
        }

    # Warm-up loads the embedder and reranker, and the chat model once a question reaches it.
    next(q for q in questions if not answer(q["question"])["refused_before_model"])
    ps_entry = next((m for m in client.ps() if m["name"] == model), {})
    rows = []
    for n, q in enumerate(questions, 1):
        row = {"id": q["id"], **answer(q["question"])}
        rows.append(row)
        print(f"{n}/{len(questions)} {q['id']}: {row['total_ms']:.0f} ms", flush=True)
    load_after = machine_load()

    generated = [r for r in rows if not r["refused_before_model"]]
    rates = [r["tokens_per_s"] for r in generated if r["tokens_per_s"]]
    write_report(
        "latency",
        {
            **run_metadata(),
            "device": "cpu" if settings.ollama.num_gpu == 0 else "gpu",
            "gpu": gpu_name(),
            "model": model,
            "gpu_share": round(gpu_share(ps_entry), 3) if ps_entry else None,
            "vram_gb": round(ps_entry["size_vram"] / 1e9, 2) if ps_entry else None,
            "reranker": settings.retrieval.reranker_model if settings.retrieval.rerank else None,
            "reranker_device": "cpu",
            "questions": len(rows),
            "reached_model": len(generated),
            "max_tokens": options["num_predict"],
            "num_ctx": options["num_ctx"],
            "cooled_before": cooled,
            "load_before": load_before,
            "load_after": load_after,
            "retrieve_ms": summary([r["retrieve_ms"] for r in rows]),
            "rerank_ms": summary([r["rerank_ms"] for r in rows]),
            "first_token_ms": summary([r["first_token_ms"] for r in generated]),
            "generation_ms": summary([r["generation_ms"] for r in generated]),
            "total_ms": summary([r["total_ms"] for r in generated]),
            "tokens_per_s_p50": round(percentile(rates, 50), 1) if rates else None,
            "per_question": [
                {k: round(v, 1) if isinstance(v, float) else v for k, v in r.items()} for r in rows
            ],
        },
    )


if __name__ == "__main__":
    main()
