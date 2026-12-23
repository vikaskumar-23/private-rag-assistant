"""Benchmark local chat models on the same RAG prompts: speed, memory and answer quality.

    uv run python -m evals.benchmark_models [--prompts N] [--runs N]

Per model: one warm-up request, then `runs` passes over the prompts. Tokens/s is Ollama's own
eval_count / eval_duration; time to first token is measured in this client while streaming;
GPU memory comes from /api/ps. Quality is the judge's verdict on the first pass's answers.
"""

import argparse
import statistics
import subprocess
from typing import Any

from app.config import load_settings
from app.rag.prompt import build_messages, is_refusal
from evals.common import (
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


def gpu_share(ps_entry: dict[str, Any]) -> float:
    return ps_entry["size_vram"] / ps_entry["size"] if ps_entry.get("size") else 0.0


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
    args = parser.parse_args()

    client = ollama_client(settings)
    retriever = app_retriever(settings, eval_embedder(settings))
    questions = sorted((q for q in load_testset() if q["gold"]), key=lambda q: q["id"])
    prompts = []
    for q in questions[: args.prompts]:
        passages = retriever.retrieve(q["question"], document_ids=None)
        prompts.append((q, passages, build_messages(q["question"], [], passages)))
    options = chat_options(settings, cfg.benchmark_max_tokens)
    installed = {m.name: m for m in client.list_models()}

    results, answers = [], {}
    for tag in args.models:
        for loaded in client.ps():
            client.unload(loaded["name"])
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
        client.unload(tag)
        info = installed[tag]
        results.append(
            {
                "tag": tag,
                "family": tag.split(":")[0],
                "parameters": info.parameter_size,
                "quantization": info.quantization,
                "size_gb": round(info.size_bytes / 1e9, 2),
                "vram_gb": round(ps_entry["size_vram"] / 1e9, 2),
                "gpu_share": round(gpu_share(ps_entry), 3),
                **summarise_runs(runs),
            }
        )

    print(f"judging with {cfg.judge_model}", flush=True)
    for row in results:
        faithful = correct = answered = 0
        for (q, passages, _), answer in zip(prompts, answers[row["tag"]], strict=True):
            if is_refusal(answer):
                continue
            raw = client.chat(
                cfg.judge_model,
                build_judge_messages(q["question"], passage_texts(passages), q["answer"], answer),
                options={"temperature": 0, "seed": settings.chat.seed},
                format=VERDICT_SCHEMA,
            )
            verdict = parse_verdict(raw)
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
            "gpu": gpu_name(),
            "prompts": len(prompts),
            "runs": args.runs,
            "max_tokens": cfg.benchmark_max_tokens,
            "judge_model": cfg.judge_model,
            "models": results,
        },
    )


if __name__ == "__main__":
    main()
