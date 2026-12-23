"""Recompute judge agreement in reports/answers.json from evals/judge_labels.jsonl.

uv run python -m evals.judge_agreement
"""

import json

from evals.common import REPORTS_DIR, write_report
from evals.judge import agreement
from evals.run_answers import load_labels


def main() -> None:
    report = json.loads((REPORTS_DIR / "answers.json").read_text(encoding="utf-8"))
    report["judge_agreement"] = agreement(load_labels(), report["items"])
    write_report("answers", report)
    print(report["judge_agreement"])


if __name__ == "__main__":
    main()
