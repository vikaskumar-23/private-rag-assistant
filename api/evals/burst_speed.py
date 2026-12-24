"""Cool-start ("burst") generation speed of each model build, to set next to the benchmark's
sustained speed.

    uv run python -m evals.burst_speed [--prompts 5]

A laptop GPU throttles within about a minute of continuous load, so the benchmark's 90
generations per model measure the sustained speed. This script waits until the GPU has cooled,
loads the model with a one-token request, then times only the first few benchmark prompts: about
what a single question gets after a pause. Both figures describe this machine, not the model.
"""

import argparse
import statistics

from app.config import load_settings
from evals.benchmark_models import benchmark_prompts, gpu_name
from evals.common import (
    chat_options,
    generate,
    gpu_state,
    machine_load,
    ollama_client,
    run_metadata,
    wait_for_cool_gpu,
    write_report,
)

COOL_C = 65.0  # well below the ~87 C where this GPU starts throttling


def main() -> None:
    settings = load_settings()
    cfg = settings.eval
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompts", type=int, default=5)
    args = parser.parse_args()

    load_before = machine_load()
    client = ollama_client(settings)
    prompts = benchmark_prompts(settings, args.prompts)
    options = chat_options(settings, cfg.benchmark_max_tokens)
    load_options = {**options, "num_predict": 1}
    rows = []
    for tag in cfg.benchmark_models:
        for loaded in client.ps():
            client.unload(loaded["name"])
        cooled = wait_for_cool_gpu(max_c=COOL_C)
        generate(client, tag, [{"role": "user", "content": "Hi"}], load_options)  # load only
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
        rows.append(
            {
                "tag": tag,
                "tokens_per_s": round(rate, 2),
                "cooled_to_c": COOL_C if cooled else None,
                "gpu_before": gpu_before,
                "gpu_after": gpu_after,
            }
        )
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
