"""Hand-label answers from the last answer evaluation, to validate the judge.

    uv run python -m evals.label_answers          # answer y/n for 30 answers

Labels go to evals/judge_labels.jsonl with a hash of the answer text, so a label never
silently applies to a regenerated answer.
"""

import json
import subprocess
import sys
from pathlib import Path

from app.config import load_settings
from evals.common import EVALS_DIR, read_jsonl
from evals.judge import answer_sha


def _items() -> dict[str, dict]:
    path = load_settings().data_dir / "eval" / "answers_full.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    return {item["id"]: item for item in map(json.loads, lines)}


def _ask(prompt: str) -> bool:
    while True:
        reply = input(prompt).strip().lower()
        if reply in {"y", "yes", "n", "no"}:
            return reply.startswith("y")


def interactive(items: dict[str, dict], labels_path: Path, target: int = 30) -> int:
    """Shows unlabelled answered questions in test-set order and records y/n answers."""
    # Only labels written for the current answer text count (answers may have been regenerated).
    current = {i["id"]: answer_sha(i["answer"]) for i in items.values()}
    labelled = {
        label["id"]
        for label in read_jsonl(labels_path)
        if current.get(label["id"]) == label["answer_sha"]
    }
    done = 0
    for item in items.values():
        if done + len(labelled) >= target:
            break
        if item["refused"] or item["id"] in labelled:
            continue
        print(f"\n=== {item['id']} ({done + len(labelled) + 1}/{target})")
        print(f"QUESTION: {item['question']}\nREFERENCE: {item['reference']}\n")
        print("\n\n".join(item["passages"]))
        print(f"\nANSWER: {item['answer']}\n")
        faithful = _ask("Is every claim in the answer supported by the passages? [y/n] ")
        correct = _ask("Does it state the key facts of the reference answer? [y/n] ")
        label = {
            "id": item["id"],
            "answer_sha": answer_sha(item["answer"]),
            "faithful": faithful,
            "correct": correct,
            "note": "",
        }
        with labels_path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(label, ensure_ascii=False) + "\n")
        done += 1
    return done


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # PDF text has characters the console lacks
    interactive(_items(), EVALS_DIR / "judge_labels.jsonl")
    for module in ("evals.judge_agreement", "evals.render_results"):
        subprocess.run([sys.executable, "-m", module], check=True)


if __name__ == "__main__":
    main()
