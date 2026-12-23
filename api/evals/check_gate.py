"""CI gate: fail when retrieval quality on the CI subset drops below the committed baseline.

uv run python -m evals.check_gate
"""

import json
import sys

from app.config import load_settings
from evals.common import EVALS_DIR, REPORTS_DIR

METRICS = ("hit_at_5", "mrr")


def check(report: dict, baseline: dict, tolerance: float) -> list[str]:
    return [
        f"{m} dropped to {report[m]:.3f} (baseline {baseline[m]:.3f}, tolerance {tolerance})"
        for m in METRICS
        if report[m] < baseline[m] - tolerance
    ]


def main() -> int:
    report = json.loads((REPORTS_DIR / "ci_retrieval.json").read_text(encoding="utf-8"))
    baseline = json.loads((EVALS_DIR / "ci_baseline.json").read_text(encoding="utf-8"))
    tolerance = load_settings().eval.ci_tolerance
    failures = check(report, baseline, tolerance)
    for m in METRICS:
        print(f"{m}: {report[m]:.3f} (baseline {baseline[m]:.3f})")
    for failure in failures:
        print(f"FAIL: {failure}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
