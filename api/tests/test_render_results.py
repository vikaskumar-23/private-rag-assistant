from evals.render_results import replace_block, retrieval_table


def test_replace_block_swaps_only_the_marked_section() -> None:
    text = "intro\n<!-- results:retrieval -->\nold\n<!-- /results:retrieval -->\noutro"
    assert replace_block(text, "retrieval", "new") == (
        "intro\n<!-- results:retrieval -->\nnew\n<!-- /results:retrieval -->\noutro"
    )


def test_retrieval_table_lists_setups_and_marks_the_default() -> None:
    report = {
        "default_setup": 2,
        "setups": [
            {
                "id": 1,
                "name": "Fixed + vector",
                "hit_at_1": 0.5,
                "hit_at_5": 0.8,
                "mrr": 0.61,
                "latency_ms_p50": 1.0,
            },
            {
                "id": 2,
                "name": "Hybrid",
                "hit_at_1": 0.6,
                "hit_at_5": 0.9,
                "mrr": 0.7,
                "latency_ms_p50": 4.0,
            },
        ],
    }
    table = retrieval_table(report)
    assert "| 1. Fixed + vector | 50.0% | 80.0% | 0.610 | 1 ms |" in table
    assert "| **2. Hybrid** (app default) | 60.0% | 90.0% | 0.700 | 4 ms |" in table


def test_replace_block_fills_an_empty_block() -> None:
    text = "<!-- results:retrieval -->\n<!-- /results:retrieval -->"
    assert replace_block(text, "retrieval", "table") == (
        "<!-- results:retrieval -->\ntable\n<!-- /results:retrieval -->"
    )


def test_answers_table_says_when_the_judge_is_not_validated() -> None:
    from evals.render_results import answers_table

    report = {
        "faithfulness": 0.9,
        "correctness": 0.8,
        "correct_refusal": 1.0,
        "false_refusal": 0.1,
        "answerable": 63,
        "unanswerable": 15,
        "judge_agreement": None,
        "latency_ms": {"p50": 20000, "p95": 30000},
        "model": "qwen3.5:4b-q4_K_M",
        "judge_model": "qwen3.5:4b-q8_0",
    }
    table = answers_table(report)
    assert "not yet validated" in table
    assert "same model family" in table
