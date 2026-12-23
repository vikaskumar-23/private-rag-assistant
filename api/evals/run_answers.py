"""Answer every test question end to end, then grade the answers with a local judge model.

    uv run python -m evals.run_answers [--limit N]

Writes reports/answers.json (metrics + every answer and verdict) and, for hand labelling,
data/eval/answers_full.jsonl with the passages each answer was based on.
"""

import argparse
import json
import time
from typing import Any

from app.config import load_settings
from app.rag.prompt import NOT_FOUND, build_messages, is_refusal, parse_citations
from app.rag.retrieve import Retriever, should_refuse
from app.rag.types import Passage
from evals.common import (
    EVALS_DIR,
    REPORTS_DIR,
    app_retriever,
    chat_options,
    eval_embedder,
    generate,
    load_testset,
    ollama_client,
    passage_texts,
    run_metadata,
    write_report,
)
from evals.judge import (
    VERDICT_SCHEMA,
    agreement,
    answer_metrics,
    build_judge_messages,
    parse_verdict,
)
from evals.metrics import first_hit_rank, percentile


def answer_one(
    retriever: Retriever, client: Any, model: str, q: dict[str, Any], options: dict[str, Any]
) -> tuple[dict[str, Any], list[Passage]]:
    """The app's answer path for one question, timed from question to full answer."""
    start = time.perf_counter()
    passages = retriever.retrieve(q["question"], document_ids=None)
    refused_early = should_refuse(passages, retriever.cfg.refusal_threshold)
    if refused_early:
        answer = NOT_FOUND
    else:
        answer = generate(client, model, build_messages(q["question"], [], passages), options)[
            "answer"
        ]
    latency_ms = (time.perf_counter() - start) * 1000
    refused = refused_early or is_refusal(answer)
    citations = [] if refused else parse_citations(answer, passages, {})
    return (
        {
            "id": q["id"],
            "type": q["type"],
            "question": q["question"],
            "reference": q["answer"],
            "answer": answer,
            "refused": refused,
            "refused_before_model": refused_early,
            "top_rerank_score": passages[0].rerank_score if passages else None,
            "gold_rank": first_hit_rank(passages, q["gold"]) if q["gold"] else None,
            "citations": [
                {"n": c["n"], "doc": c["document_id"], "page": c["page"]} for c in citations
            ],
            "latency_ms": round(latency_ms, 1),
        },
        passages,
    )


def load_labels() -> list[dict[str, Any]]:
    path = EVALS_DIR / "judge_labels.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main() -> None:
    settings = load_settings()
    cfg = settings.eval
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None, help="only the first N questions")
    args = parser.parse_args()

    client = ollama_client(settings)
    retriever = app_retriever(settings, eval_embedder(settings))
    questions = load_testset()[: args.limit]
    options = chat_options(settings)

    items, contexts = [], []
    for q in questions:
        item, passages = answer_one(retriever, client, cfg.answer_model, q, options)
        items.append(item)
        contexts.append(passage_texts(passages))
        print(f"{q['id']} refused={item['refused']} {item['latency_ms']:.0f} ms", flush=True)
    client.unload(cfg.answer_model)

    for q, item, context in zip(questions, items, contexts, strict=True):
        item["verdict"] = None
        if item["refused"]:
            continue
        raw = client.chat(
            cfg.judge_model,
            build_judge_messages(q["question"], context, q["answer"] or "(none)", item["answer"]),
            options={"temperature": 0, "seed": settings.chat.seed},
            format=VERDICT_SCHEMA,
        )
        item["verdict"] = parse_verdict(raw)
        if q["type"] == "unanswerable":
            item["verdict"]["correct"] = False  # answering an unanswerable question is never right
        print(f"{q['id']} judged {item['verdict']}", flush=True)
    client.unload(cfg.judge_model)

    full = settings.data_dir / "eval" / "answers_full.jsonl"
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(
        "".join(
            json.dumps({**item, "passages": ctx}, ensure_ascii=False) + "\n"
            for item, ctx in zip(items, contexts, strict=True)
        ),
        encoding="utf-8",
    )

    latencies = [i["latency_ms"] for i in items]
    labels = load_labels()
    r = settings.retrieval
    write_report(
        "answers",
        {
            **run_metadata(),
            "model": cfg.answer_model,
            "judge_model": cfg.judge_model,
            "pipeline": {
                "chunking": settings.chunking.strategy,
                "mode": r.mode,
                "reranker": r.reranker_model if r.rerank else None,
                "refusal_threshold": r.refusal_threshold,
                "top_k": r.top_k,
            },
            "questions": len(items),
            **answer_metrics(items),
            "latency_ms": {
                "p50": round(percentile(latencies, 50)),
                "p95": round(percentile(latencies, 95)),
            },
            "judge_agreement": agreement(labels, items) if labels else None,
            "items": items,
        },
    )
    print(f"wrote {REPORTS_DIR / 'answers.json'}")


if __name__ == "__main__":
    main()
