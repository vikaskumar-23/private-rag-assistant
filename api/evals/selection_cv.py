"""How optimistic is the chosen retrieval setup? Cross-validates the choice among the four setups
using the per-question ranks in reports/retrieval.json (no models needed).

    uv run python -m evals.selection_cv
"""

import json
import statistics

from evals.common import REPORTS_DIR, run_metadata, write_report
from evals.metrics import cross_validated_selection


def main() -> None:
    retrieval = json.loads((REPORTS_DIR / "retrieval.json").read_text(encoding="utf-8"))
    ranks = {s["name"]: s["ranks"] for s in retrieval["setups"]}
    runs = [cross_validated_selection(ranks, folds=5, seed=seed) for seed in range(10)]
    chosen = next(s for s in retrieval["setups"] if s["id"] == retrieval["default_setup"])
    report = {
        **run_metadata(),
        "source": f"reports/retrieval.json at commit {retrieval['git_commit']}",
        "folds": 5,
        "repeats": len(runs),
        "in_sample": {
            "setup": chosen["name"],
            "hit_at_5": chosen["hit_at_5"],
            "mrr": chosen["mrr"],
        },
        "cross_validated": {
            "hit_at_5": round(statistics.mean(r["hit_at_5"] for r in runs), 4),
            "mrr": round(statistics.mean(r["mrr"] for r in runs), 4),
        },
        "times_each_setup_was_chosen": {
            name: sum(r["chosen"].count(name) for r in runs) for name in ranks
        },
        "note": "Only the choice among the four setups is cross-validated; the chunk size and the "
        "reranker were also picked on these questions, so the true held-out figure may be lower.",
    }
    write_report("selection_cv", report)
    print(report["in_sample"], report["cross_validated"], report["times_each_setup_was_chosen"])


if __name__ == "__main__":
    main()
