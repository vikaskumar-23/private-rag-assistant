"""A second judge from another model family grades the answers of the last run, without seeing the
first judge's verdicts. How often the two agree goes into reports/answers.json.

    uv run python -m evals.second_judge
"""

import json

from app.config import load_settings
from evals import judge_agreement
from evals.common import ollama_client, read_jsonl
from evals.judge import VERDICT_SCHEMA, answer_sha, build_judge_messages, parse_verdict
from evals.run_hr import JUDGE, JUDGE_CTX, SEED


def main() -> None:
    settings = load_settings()
    client = ollama_client(settings)
    labels = []
    for item in read_jsonl(settings.data_dir / "eval" / "answers_full.jsonl"):
        if item["refused"]:
            continue
        messages = build_judge_messages(
            item["question"], item["passages"], item["reference"] or "(none)", item["answer"]
        )
        options = {"temperature": 0, "seed": SEED, "num_ctx": JUDGE_CTX}
        verdict = parse_verdict(
            client.chat(JUDGE, messages, options=options, format=VERDICT_SCHEMA)
        )
        label = {"id": item["id"], "answer_sha": answer_sha(item["answer"])}
        label |= {"faithful": verdict["faithful"], "correct": verdict["correct"]}
        labels.append({**label, "note": verdict["reason"], "labeller": JUDGE})
        print(label, flush=True)
    judge_agreement.SECOND_AI.write_text(
        "".join(json.dumps(label, ensure_ascii=False) + "\n" for label in labels),
        encoding="utf-8",
        newline="\n",
    )
    judge_agreement.main()


if __name__ == "__main__":
    main()
