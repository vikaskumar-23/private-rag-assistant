"""Hand-label answers from the last answer evaluation, to validate the judge.

    uv run python -m evals.label_answers          # the simple way: answer y/n for 30 answers

Or one at a time:
    uv run python -m evals.label_answers --list
    uv run python -m evals.label_answers --show q012
    uv run python -m evals.label_answers --label q012 --faithful yes --correct no --note "..."

Labels go to evals/judge_labels.jsonl with a hash of the answer text, so a label never
silently applies to a regenerated answer.
"""

import argparse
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


def _yes(value: str) -> bool:
    if value.lower() not in {"yes", "no"}:
        raise argparse.ArgumentTypeError("use yes or no")
    return value.lower() == "yes"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="answered items and whether labelled")
    parser.add_argument("--show", metavar="ID")
    parser.add_argument("--label", metavar="ID")
    parser.add_argument("--faithful", type=_yes)
    parser.add_argument("--correct", type=_yes)
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # PDF text has characters the console lacks
    items = _items()
    labels_path = EVALS_DIR / "judge_labels.jsonl"
    labelled = set()
    if labels_path.exists():
        labelled = {label["id"] for label in read_jsonl(labels_path)}

    if not (args.list or args.show or args.label):
        interactive(items, labels_path)
        for module in ("evals.judge_agreement", "evals.render_results"):
            subprocess.run([sys.executable, "-m", module], check=True)
        return
    if args.list:
        for item in items.values():
            if not item["refused"]:
                done = "labelled" if item["id"] in labelled else ""
                print(f"{item['id']} {item['type']:<12} {done}")
    elif args.show:
        item = items[args.show]
        print(f"QUESTION: {item['question']}\nREFERENCE: {item['reference']}\n")
        print("\n\n".join(item["passages"]))
        # The judge's verdict is deliberately not shown: labels must be blind to it.
        print(f"\nANSWER: {item['answer']}")
    elif args.label:
        if args.faithful is None or args.correct is None:
            parser.error("--label needs --faithful and --correct")
        item = items[args.label]
        label = {
            "id": item["id"],
            "answer_sha": answer_sha(item["answer"]),
            "faithful": args.faithful,
            "correct": args.correct,
            "note": args.note,
        }
        with labels_path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(label, ensure_ascii=False) + "\n")
        print(f"labelled {item['id']}")


if __name__ == "__main__":
    main()
