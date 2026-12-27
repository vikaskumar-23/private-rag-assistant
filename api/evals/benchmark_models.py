"""Benchmark local chat models on the same RAG prompts: speed, memory and answer quality.

    uv run python -m evals.benchmark_models [--prompts N] [--runs N] [--resume]

Each finished model is checkpointed under data/eval/, so after an interruption `--resume`
continues where it stopped. Judge verdicts are cached by a hash of exactly what the judge receives
(model, options, and messages with question, passages, reference and answer)
and kept between runs: re-timing the models re-judges only answers that changed.

Per model: wait until the GPU has cooled below 80 C (a hot laptop GPU throttles), one warm-up
request, then `runs` passes over the prompts. Tokens/s is Ollama's own
eval_count / eval_duration; time to first token is measured in this client while streaming;
GPU memory comes from /api/ps. Quality is the judge's verdict on the first pass's answers.
"""

import argparse
import hashlib
import json
import statistics
import subprocess
from typing import Any

from app.config import load_settings
from app.rag.llm import chat_options
from app.rag.prompt import build_messages, is_refusal
from evals.common import (
    app_retriever,
    append_jsonl,
    eval_embedder,
    generate,
    gpu_state,
    guard_checkpoint,
    judge_options,
    load_testset,
    machine_load,
    ollama_client,
    passage_texts,
    read_jsonl,
    run_metadata,
    testset_sha,
    wait_for_cool_gpu,
    write_report,
)
from evals.judge import VERDICT_SCHEMA, build_judge_messages, parse_verdict
from evals.metrics import percentile


def summarise_runs(runs: list[dict[str, Any]]) -> dict[str, float]:
    rates = [
        r["stats"]["eval_count"] / r["stats"]["eval_duration"] * 1e9
        for r in runs
        if r["stats"].get("eval_duration")
    ]
    ttft = [r["ttft_ms"] for r in runs]
    return {
        "tokens_per_s": round(statistics.median(rates), 2) if rates else 0.0,
        "ttft_ms_p50": round(percentile(ttft, 50), 1),
        "ttft_ms_p95": round(percentile(ttft, 95), 1),
        "total_ms_p50": round(percentile([r["total_ms"] for r in runs], 50), 1),
    }


def verdict_key(judge: str, options: dict[str, Any], messages: list[dict[str, Any]]) -> str:
    """Hash of exactly what the judge receives, so a verdict is reused only for identical input."""
    payload = json.dumps([judge, options, messages], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def gpu_share(ps_entry: dict[str, Any]) -> float:
    return ps_entry["size_vram"] / ps_entry["size"] if ps_entry.get("size") else 0.0


def benchmark_prompts(settings: Any, n: int) -> list[tuple[dict[str, Any], Any, Any]]:
    """The first n answerable questions with the app's retrieved passages, as chat messages."""
    retriever = app_retriever(settings, eval_embedder(settings))
    questions = sorted((q for q in load_testset() if q["gold"]), key=lambda q: q["id"])
    prompts = []
    for q in questions[:n]:
        passages = retriever.with_neighbours(retriever.retrieve(q["question"], document_ids=None))
        prompts.append((q, passages, build_messages(q["question"], [], passages)))
    return prompts


def gpu_name() -> str:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        name, memory = out.splitlines()[0].split(", ")
        return f"{name} ({memory})"
    except (OSError, subprocess.CalledProcessError, ValueError, IndexError):
        return "unknown GPU"


def main() -> None:
    settings = load_settings()
    cfg = settings.eval
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompts", type=int, default=cfg.benchmark_prompts)
    parser.add_argument("--runs", type=int, default=cfg.benchmark_runs)
    parser.add_argument("--models", nargs="*", default=cfg.benchmark_models)
    parser.add_argument("--resume", action="store_true", help="continue an interrupted run")
    parser.add_argument(
        "--max-new", type=int, help="stop after timing this many models (resume later)"
    )
    args = parser.parse_args()
    work = settings.data_dir / "eval"
    work.mkdir(parents=True, exist_ok=True)
    models_path, verdicts_path = (
        work / "benchmark_partial.jsonl",
        work / "benchmark_verdict_cache.jsonl",
    )
    if not args.resume:
        models_path.unlink(missing_ok=True)
    started = guard_checkpoint(
        work,
        "benchmark",
        {
            "models": args.models,
            "prompts": args.prompts,
            "runs": args.runs,
            "max_tokens": cfg.benchmark_max_tokens,
            "judge_model": cfg.judge_model,
            "chunking": settings.chunking.model_dump(),
            "retrieval": settings.retrieval.model_dump(),
            "testset_sha": testset_sha(),
        },
        args.resume,
    )
    finished = {r["row"]["tag"]: r for r in read_jsonl(models_path)}
    verdicts = {r["key"]: r["verdict"] for r in read_jsonl(verdicts_path)}

    load_before = machine_load()  # before this script builds its index
    client = ollama_client(settings)
    prompts = benchmark_prompts(settings, args.prompts)
    options = chat_options(settings, cfg.benchmark_max_tokens)
    installed = {m.name: m for m in client.list_models()}

    results, answers = [], {}
    timed = 0
    for tag in args.models:
        if tag in finished:
            results.append(finished[tag]["row"])
            answers[tag] = finished[tag]["answers"]
            print(f"{tag}: already measured, skipping", flush=True)
            continue
        if args.max_new is not None and timed >= args.max_new:
            print("stopping here; run again with --resume to time the rest", flush=True)
            return
        timed += 1
        for loaded in client.ps():
            client.unload(loaded["name"])
        cooled = wait_for_cool_gpu()
        gpu_before = machine_load()
        print(f"{tag}: warm-up", flush=True)
        generate(client, tag, prompts[0][2], options)
        ps_entry = next(m for m in client.ps() if m["name"] == tag)
        runs: list[dict[str, Any]] = []
        for run in range(args.runs):
            for i, (_, _, messages) in enumerate(prompts):
                result = generate(client, tag, messages, options)
                runs.append(result)
                if run == 0:
                    answers.setdefault(tag, []).append(result["answer"])
                print(f"  run {run + 1} prompt {i + 1}: {result['ttft_ms']:.0f} ms", flush=True)
        gpu_after = gpu_state()
        client.unload(tag)
        info = installed[tag]
        row = {
            "tag": tag,
            "family": tag.split(":")[0],
            "parameters": info.parameter_size,
            "quantization": info.quantization,
            "size_gb": round(info.size_bytes / 1e9, 2),
            "vram_gb": round(ps_entry["size_vram"] / 1e9, 2),
            "gpu_share": round(gpu_share(ps_entry), 3),
            **summarise_runs(runs),
            "cooled_before": cooled,
            "gpu_before": gpu_before,
            "gpu_after": gpu_after,
        }
        results.append(row)
        append_jsonl(models_path, {"row": row, "answers": answers[tag]})

    load_after = machine_load()
    print(f"judging with {cfg.judge_model}", flush=True)
    reused = 0
    for row in results:
        faithful = correct = answered = 0
        for (q, passages, _), answer in zip(prompts, answers[row["tag"]], strict=True):
            if is_refusal(answer):
                continue
            judge_messages = build_judge_messages(
                q["question"], passage_texts(passages), q["answer"], answer
            )
            key = verdict_key(cfg.judge_model, judge_options(settings), judge_messages)
            if key in verdicts:
                reused += 1
            else:
                raw = client.chat(
                    cfg.judge_model,
                    judge_messages,
                    options=judge_options(settings),
                    format=VERDICT_SCHEMA,
                )
                verdicts[key] = parse_verdict(raw)
                append_jsonl(verdicts_path, {"key": key, "verdict": verdicts[key]})
            verdict = verdicts[key]
            answered += 1
            faithful += verdict["faithful"]
            correct += verdict["correct"]
        row["faithfulness"] = round(faithful / answered, 4) if answered else 0.0
        row["correctness"] = round(correct / len(prompts), 4)
    client.unload(cfg.judge_model)

    write_report(
        "benchmark",
        {
            **run_metadata(),
            "started_commit": started["started_commit"],
            "gpu": gpu_name(),
            "prompts": len(prompts),
            "runs": args.runs,
            "max_tokens": cfg.benchmark_max_tokens,
            "judge_model": cfg.judge_model,
            "verdicts_reused": reused,
            "load_before": load_before,
            "load_after": load_after,
            "models": results,
        },
    )


if __name__ == "__main__":
    main()
