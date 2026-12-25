"""Recompute judge agreement in reports/answers.json from labels written without seeing the
judge's verdicts: evals/judge_labels.jsonl if a person has labelled, otherwise
evals/judge_labels_claude.jsonl, written by a second AI model (Claude). The report says which.

uv run python -m evals.judge_agreement
"""

import json

from evals.common import EVALS_DIR, REPORTS_DIR, read_jsonl, write_report
from evals.judge import agreement

PERSON, SECOND_AI = EVALS_DIR / "judge_labels.jsonl", EVALS_DIR / "judge_labels_claude.jsonl"


def main() -> None:
    report = json.loads((REPORTS_DIR / "answers.json").read_text(encoding="utf-8"))
    path, by = (PERSON, "person") if PERSON.exists() else (SECOND_AI, "second_ai")
    report["judge_agreement"] = {**agreement(read_jsonl(path), report["items"]), "labelled_by": by}
    write_report("answers", report)
    print(report["judge_agreement"])


if __name__ == "__main__":
    main()
