import json
from pathlib import Path

import pytest

from evals.common import append_jsonl, guard_checkpoint, read_jsonl


def test_read_jsonl_ignores_a_half_written_last_line(tmp_path: Path) -> None:
    path = tmp_path / "c.jsonl"
    append_jsonl(path, {"id": "q1"})
    with path.open("a", encoding="utf-8") as fh:
        fh.write('{"id": "q2", "ans')  # process killed mid-write
    assert read_jsonl(path) == [{"id": "q1"}]
    assert read_jsonl(tmp_path / "missing.jsonl") == []


def test_resume_refuses_a_checkpoint_made_with_other_settings(tmp_path: Path) -> None:
    guard_checkpoint(tmp_path, "answers", {"model": "a", "top_k": 5}, resume=False)
    guard_checkpoint(tmp_path, "answers", {"model": "a", "top_k": 5}, resume=True)
    with pytest.raises(SystemExit, match="top_k"):
        guard_checkpoint(tmp_path, "answers", {"model": "a", "top_k": 3}, resume=True)
    saved = json.loads((tmp_path / "answers_meta.json").read_text(encoding="utf-8"))
    assert saved["model"] == "a" and "started_commit" in saved


def test_a_fresh_run_replaces_old_settings(tmp_path: Path) -> None:
    guard_checkpoint(tmp_path, "bench", {"runs": 3}, resume=False)
    guard_checkpoint(tmp_path, "bench", {"runs": 1}, resume=False)
    guard_checkpoint(tmp_path, "bench", {"runs": 1}, resume=True)
