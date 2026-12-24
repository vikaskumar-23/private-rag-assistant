"""Cool-start generation speed of each model build, next to the benchmark's sustained speed.

    uv run python -m evals.burst_speed [--prompts 5] [--resume]

A laptop GPU throttles within about a minute of continuous load, so the benchmark's 90
generations per model measure the sustained speed. This script waits until the GPU is back at
its idle temperature (about 71-73 C on this laptop in normal use), loads the model with a
one-token request, then times only the first few benchmark prompts: about what one question gets
after a pause. Each model's row is saved as it finishes, so `--resume` loses nothing. Both
figures describe this machine, not the model.
"""

import argparse
import statistics
import time

from app.config import load_settings
from app.rag.llm import OllamaError
from evals.benchmark_models import benchmark_prompts, gpu_name
from evals.common import (
    append_jsonl,
    chat_options,
    generate,
    gpu_state,
    machine_load,
    ollama_client,
    read_jsonl,
    run_metadata,
    wait_for_cool_gpu,
    write_report,
)

COOL_C = 73.0  # what this GPU reaches at idle in normal use; it throttles at about 87 C


def main() -> None:
    settings = load_settings()
    cfg = settings.eval
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompts", type=int, default=5)
    parser.add_argument("--resume", action="store_true", help="keep models already measured")
    args = parser.parse_args()
    partial = settings.data_dir / "eval" / "burst_partial.jsonl"
    partial.parent.mkdir(parents=True, exist_ok=True)
    if not args.resume:
        partial.unlink(missing_ok=True)
    done = {r["tag"]: r for r in read_jsonl(partial)}

    load_before = machine_load()
    client = ollama_client(settings)
    prompts = benchmark_prompts(settings, args.prompts)
    options = chat_options(settings, cfg.benchmark_max_tokens)
    load_options = {**options, "num_predict": 1}
    rows = []
    for tag in cfg.benchmark_models:
        if tag in done:
            rows.append(done[tag])
            continue
        for loaded in client.ps():
            client.unload(loaded["name"])
        cooled = wait_for_cool_gpu(max_c=COOL_C, timeout_s=180)
        try:
            generate(client, tag, [{"role": "user", "content": "Hi"}], load_options)  # load only
        except OllamaError as exc:
            # Seen once: the CUDA runner failed to start and loaded fine a minute later.
            print(f"{tag}: load failed ({exc}); retrying once", flush=True)
            time.sleep(20)
            generate(client, tag, [{"role": "user", "content": "Hi"}], load_options)
        gpu_before = gpu_state()
        runs = [generate(client, tag, messages, options) for _, _, messages in prompts]
        gpu_after = gpu_state()
        client.unload(tag)
        rates = [
            r["stats"]["eval_count"] / r["stats"]["eval_duration"] * 1e9
            for r in runs
            if r["stats"].get("eval_duration")
        ]
        rate = statistics.median(rates) if rates else 0.0
        row = {
            "tag": tag,
            "tokens_per_s": round(rate, 2),
            "cooled_to_c": COOL_C if cooled else None,
            "gpu_before": gpu_before,
            "gpu_after": gpu_after,
        }
        rows.append(row)
        append_jsonl(partial, row)
        print(f"{tag}: {rate:.1f} tokens/s", flush=True)
    write_report(
        "burst",
        {
            **run_metadata(),
            "gpu": gpu_name(),
            "prompts": len(prompts),
            "max_tokens": cfg.benchmark_max_tokens,
            "load_before": load_before,
            "models": rows,
        },
    )


if __name__ == "__main__":
    main()
