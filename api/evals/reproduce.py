"""Rerun the main evaluation from the committed corpus and test set.

    uv run python -m evals.reproduce                 # retrieval, answers, benchmark, docs tables
    uv run python -m evals.reproduce --skip-benchmark

Needs Ollama running with the models listed in config.yaml. The benchmark alone takes a
couple of hours on a 6 GB laptop GPU.

Not run by this; each has its own command (python -m evals.<name>) and report: selection_cv,
judge_agreement, burst_speed, measure_latency, run_extra and run_images.
"""

import argparse
import subprocess
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-benchmark", action="store_true")
    args = parser.parse_args()
    steps = ["evals.run_retrieval", "evals.run_answers"]
    if not args.skip_benchmark:
        steps.append("evals.benchmark_models")
    steps.append("evals.render_results")
    for module in steps:
        print(f"\n=== {module}", flush=True)
        if subprocess.run([sys.executable, "-m", module]).returncode != 0:
            print(f"{module} failed; stopping.")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
