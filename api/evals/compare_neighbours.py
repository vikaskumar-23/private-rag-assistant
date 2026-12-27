"""The project's own questions, as written and reworded, with 0, 1 and 2 neighbouring chunks.

    uv run python -m evals.compare_neighbours --where "this laptop"

Reports only: the public questions choose the setting (evals/run_hr.py). Writes
reports/neighbours.json, and reports/answers.json for the app's own setting.
"""

import argparse
import json
import subprocess
import sys

from app.config import load_settings
from evals.common import REPORTS_DIR, run_metadata, write_report

SETS = {"test set": "testset.jsonl", "reworded": "testset_reworded.jsonl"}
KEEP = ("answerable", "unanswerable", "faithfulness", "correctness")
KEEP += ("correct_refusal", "false_refusal")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--where", required=True, help="the machine, for the report")
    args = parser.parse_args()
    used = load_settings().retrieval.neighbours
    rows = []
    # The app's setting on the test set comes last: its answers stay in data/eval for the
    # second judge (evals/second_judge.py).
    runs = [(name, n) for name in SETS for n in (0, 1, 2)]
    for name, n in sorted(runs, key=lambda run: run == ("test set", used)):
        report = "answers" if (name, n) == ("test set", used) else "neighbours_run"
        command = [sys.executable, "-m", "evals.run_answers", "--questions", SETS[name]]
        command += ["--neighbours", str(n), "--name", report, "--where", args.where]
        subprocess.run(command, check=True)
        result = json.loads((REPORTS_DIR / f"{report}.json").read_text(encoding="utf-8"))
        rows.append({"questions": name, "neighbours": n, **{k: result[k] for k in KEEP}})
        print(rows[-1], flush=True)
    (REPORTS_DIR / "neighbours_run.json").unlink()
    rows.sort(key=lambda row: (row["questions"] == "reworded", row["neighbours"]))
    write_report("neighbours", {**run_metadata(), "where": args.where, "used": used, "runs": rows})


if __name__ == "__main__":
    main()
