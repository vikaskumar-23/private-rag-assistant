"""Answer every test question end to end, then grade the answers with a local judge model.

    uv run python -m evals.run_answers [--limit N]

Writes reports/answers.json (metrics + every answer and verdict) and, for hand labelling,
data/eval/answers_full.jsonl with the passages each answer was based on. --questions, --neighbours
and --name measure other questions or settings into a report of their own.
"""

import argparse
import json
import time
from typing import Any

from app.config import load_settings
from app.rag.llm import chat_options
from app.rag.prompt import NOT_FOUND, build_messages, is_refusal, parse_citations
from app.rag.retrieve import Retriever, should_refuse
from app.rag.types import Passage
from evals.common import (
    EVALS_DIR,
    REPORTS_DIR,
    app_retriever,
    append_jsonl,
    eval_embedder,
    generate,
    guard_checkpoint,
    judge_options,
    load_testset,
    ollama_client,
    passage_texts,
    read_jsonl,
    run_metadata,
    testset_sha,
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
    gold_rank = first_hit_rank(passages, q["gold"]) if q["gold"] else None
    refused_early = should_refuse(passages, retriever.cfg.refusal_threshold)
    passages = retriever.with_neighbours(passages)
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
            "gold_rank": gold_rank,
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
    parser.add_argument("--resume", action="store_true", help="continue an interrupted run")
    parser.add_argument("--questions", default="testset.jsonl", help="question file in evals/")
    parser.add_argument("--neighbours", type=int, default=settings.retrieval.neighbours)
    parser.add_argument("--name", default="answers", help="the report's name")
    parser.add_argument("--where", default=None, help="the machine, if it is not this laptop")
    args = parser.parse_args()
    settings.retrieval.neighbours = args.neighbours

    client = ollama_client(settings)
    questions = load_testset(EVALS_DIR / args.questions)[: args.limit]
    options = chat_options(settings)
    # Checkpoints, so a long run survives a restart: answered items, then verdicts.
    work = settings.data_dir / "eval"
    work.mkdir(parents=True, exist_ok=True)
    answered_path, judged_path = work / "answers_partial.jsonl", work / "verdicts_partial.jsonl"
    started = guard_checkpoint(
        work,
        "answers",
        {
            "answer_model": cfg.answer_model,
            "judge_model": cfg.judge_model,
            "chunking": settings.chunking.model_dump(),
            "retrieval": settings.retrieval.model_dump(),
            "options": options,
            "limit": args.limit,
            "questions": args.questions,
            "testset_sha": testset_sha(EVALS_DIR / args.questions),
        },
        args.resume,
    )
    done = {r["id"]: r for r in read_jsonl(answered_path)} if args.resume else {}
    verdicts = {r["id"]: r["verdict"] for r in read_jsonl(judged_path)} if args.resume else {}
    if not args.resume:
        answered_path.unlink(missing_ok=True)
        judged_path.unlink(missing_ok=True)

    todo = [q for q in questions if q["id"] not in done]
    if todo:
        retriever = app_retriever(settings, eval_embedder(settings))
        for q in todo:
            item, passages = answer_one(retriever, client, cfg.answer_model, q, options)
            done[q["id"]] = {**item, "passages": passage_texts(passages)}
            append_jsonl(answered_path, done[q["id"]])
            print(f"{q['id']} refused={item['refused']} {item['latency_ms']:.0f} ms", flush=True)
        client.unload(cfg.answer_model)

    items, contexts = [], []
    for q in questions:
        record = dict(done[q["id"]])
        contexts.append(record.pop("passages"))
        items.append(record)

    for q, item, context in zip(questions, items, contexts, strict=True):
        item["verdict"] = None
        if item["refused"]:
            continue
        if q["id"] not in verdicts:
            raw = client.chat(
                cfg.judge_model,
                build_judge_messages(
                    q["question"], context, q["answer"] or "(none)", item["answer"]
                ),
                options=judge_options(settings),
                format=VERDICT_SCHEMA,
            )
            verdicts[q["id"]] = parse_verdict(raw)
            append_jsonl(judged_path, {"id": q["id"], "verdict": verdicts[q["id"]]})
            print(f"{q['id']} judged {verdicts[q['id']]}", flush=True)
        item["verdict"] = dict(verdicts[q["id"]])
        if q["type"] == "unanswerable":
            item["verdict"]["correct"] = False  # answering an unanswerable question is never right
    client.unload(cfg.judge_model)

    full = work / "answers_full.jsonl"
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
        args.name,
        {
            **run_metadata(),
            "where": args.where,
            "started_commit": started["started_commit"],
            "device": "cpu" if settings.ollama.num_gpu == 0 else "gpu if available",
            "model": cfg.answer_model,
            "judge_model": cfg.judge_model,
            "pipeline": {
                "chunking": settings.chunking.strategy,
                "mode": r.mode,
                "reranker": r.reranker_model if r.rerank else None,
                "refusal_threshold": r.refusal_threshold,
                "top_k": r.top_k,
                "neighbours": r.neighbours,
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
    print(f"wrote {REPORTS_DIR / args.name}.json")


if __name__ == "__main__":
    main()
