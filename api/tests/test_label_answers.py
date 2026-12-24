import json

from evals import label_answers
from evals.judge import answer_sha


def test_interactive_session_labels_answers_in_order(tmp_path, monkeypatch) -> None:
    items = {
        f"q{i}": {
            "id": f"q{i}",
            "type": "fact",
            "refused": i == 2,
            "question": "Q",
            "reference": "R",
            "passages": ["[1] p"],
            "answer": f"A{i}",
        }
        for i in range(1, 5)
    }
    labels = tmp_path / "labels.jsonl"
    replies = iter(["y", "n", "yes", "no"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(replies))

    done = label_answers.interactive(items, labels, target=2)

    assert done == 2
    written = [json.loads(line) for line in labels.read_text().splitlines()]
    assert [w["id"] for w in written] == ["q1", "q3"]  # q2 was a refusal: nothing to judge
    assert written[0] == {
        "id": "q1",
        "answer_sha": answer_sha("A1"),
        "faithful": True,
        "correct": False,
        "note": "",
    }
    assert written[1]["faithful"] is True and written[1]["correct"] is False
