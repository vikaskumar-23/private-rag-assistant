"""Reproduce every reported number from the committed corpus and test set.

    uv run python -m evals.reproduce                 # retrieval, answers, benchmark, docs tables
    uv run python -m evals.reproduce --skip-benchmark

Needs Ollama running with the models listed in config.yaml. The benchmark alone takes a
couple of hours on a 6 GB laptop GPU.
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
