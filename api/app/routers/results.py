import json
from typing import Any

from fastapi import APIRouter

from app.deps import StateDep

router = APIRouter(prefix="/api")

REPORTS = (
    "retrieval",
    "threshold",
    "answers",
    "benchmark",
    "latency",
    "burst",
    "extra_comparisons",
    "images",
    "extra_reworded",
    "hr_choose",
    "hr_report",
    "neighbours",
)


@router.get("/results")
def results(state: StateDep) -> dict[str, Any]:
    """The committed evaluation reports (null for any that has not been generated yet)."""
    found: dict[str, Any] = {}
    for name in REPORTS:
        path = state.reports_dir / f"{name}.json"
        found[name] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    return found
