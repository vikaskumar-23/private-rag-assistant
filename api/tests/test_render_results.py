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
    report |= {"questions": 10, "best_fixed_size": {"size": 400, "overlap": 75}}
    table = retrieval_table(report)
    assert "| 1. Fixed + vector | 50.0% | 80.0% (8 of 10) | 0.610 | 1 ms |" in table
    assert "| **2. Hybrid** (app default) | 60.0% | 90.0% (9 of 10) | 0.700 | 4 ms |" in table
    assert "Fixed chunks: 400 characters with 75 overlap" in table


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
    assert "not yet checked" in table
    agreement = {"n": 30, "faithful": 0.93, "correct": 0.97, "overall": 0.9}
    by_ai = answers_table({**report, "judge_agreement": {**agreement, "labelled_by": "second_ai"}})
    assert "27 of 30 (labels by a second AI (Claude), not a person)" in by_ai
    assert "same model family" in table
    assert "CPU only" not in table
    assert "CPU only" in answers_table({**report, "device": "cpu"})


def test_latency_table_lists_each_stage_and_the_machine_state() -> None:
    from evals.render_results import latency_table

    p = {"p50": 1000, "p95": 2000}
    report = {
        "device": "gpu",
        "gpu": "RTX 3060 Laptop GPU (6144 MiB)",
        "model": "qwen3.5:4b-q4_K_M",
        "reranker": "BAAI/bge-reranker-base",
        "questions": 78,
        "reached_model": 66,
        "max_tokens": 768,
        "retrieve_ms": p,
        "rerank_ms": p,
        "first_token_ms": p,
        "generation_ms": p,
        "total_ms": {"p50": 7100, "p95": 10400},
        "load_before": {"cpu_percent": 15.0, "gpu_temperature_c": 79.0},
    }
    table = latency_table(report)
    assert "| Full answer | 7.1 s | 10.4 s |" in table
    assert "66 of 78" in table
    assert "15% CPU" in table and "79 C" in table


def test_benchmark_table_states_the_gpu_temperatures() -> None:
    from evals.render_results import benchmark_table

    model = {
        "tag": "m:q4",
        "tokens_per_s": 20.0,
        "ttft_ms_p50": 100,
        "ttft_ms_p95": 300,
        "vram_gb": 3.1,
        "gpu_share": 1.0,
        "faithfulness": 0.9,
        "correctness": 0.8,
    }
    report = {"gpu": "GPU", "prompts": 30, "runs": 3, "max_tokens": 256}
    hot = {
        **model,
        "gpu_before": {"gpu_temperature_c": 79.3},
        "gpu_after": {"gpu_temperature_c": 92.6},
    }
    assert "79-79 C before" in benchmark_table({**report, "models": [hot]})
    assert "C before" not in benchmark_table({**report, "models": [model]})


def test_benchmark_table_puts_burst_next_to_sustained_speed() -> None:
    from evals.render_results import benchmark_table

    model = {
        "tag": "m:q4",
        "tokens_per_s": 20.0,
        "ttft_ms_p50": 100,
        "ttft_ms_p95": 300,
        "vram_gb": 3.1,
        "gpu_share": 1.0,
        "faithfulness": 0.9,
        "correctness": 0.8,
    }
    report = {"gpu": "GPU", "prompts": 30, "runs": 3, "max_tokens": 256, "models": [model]}
    burst = {
        "prompts": 5,
        "models": [
            {
                "tag": "m:q4",
                "tokens_per_s": 61.0,
                "gpu_before": {"gpu_temperature_c": 79.0, "gpu_sm_clock_mhz": 210.0},
                "gpu_after": {"gpu_temperature_c": 88.0, "gpu_sm_clock_mhz": 900.0},
            }
        ],
    }
    table = benchmark_table(report, burst)
    assert "| `m:q4` | 61.0 | 20.0 |" in table
    assert "Cool start" in table and "Sustained" in table
    assert "this laptop" in table


def test_latency_table_survives_a_run_where_nothing_reached_the_model() -> None:
    from evals.render_results import latency_table

    p = {"p50": 1000, "p95": 2000}
    report = {
        "device": "gpu",
        "gpu": "GPU",
        "model": "m",
        "reranker": "r",
        "questions": 3,
        "reached_model": 0,
        "max_tokens": 768,
        "retrieve_ms": p,
        "rerank_ms": p,
        "first_token_ms": {},
        "generation_ms": {},
        "total_ms": {},
    }
    assert "| Full answer | n/a | n/a |" in latency_table(report)


def test_answers_table_says_who_refused() -> None:
    from evals.render_results import answers_table

    def item(kind: str, refused: bool, before: bool) -> dict:
        return {"type": kind, "refused": refused, "refused_before_model": before}

    report = {
        "faithfulness": 0.9,
        "correctness": 0.8,
        "correct_refusal": 1.0,
        "false_refusal": 0.1,
        "answerable": 3,
        "unanswerable": 3,
        "judge_agreement": None,
        "latency_ms": {"p50": 1000, "p95": 2000},
        "model": "a:1",
        "judge_model": "b:1",
        "items": [
            item("unanswerable", True, True),
            item("unanswerable", True, True),
            item("unanswerable", True, False),
            item("fact", True, True),
            item("fact", True, False),
            item("fact", False, False),
        ],
    }
    table = answers_table(report)
    assert "the score threshold stopped 2 before the model and the model refused 1" in table
    assert "1 by the threshold and 1 by the model" in table


def test_extra_comparisons_table_says_where_and_has_counts() -> None:
    from evals.render_results import extra_table

    report = {
        "where": "a college server",
        "questions": 63,
        "variants": [
            {"id": "app", "name": "The app", "hits_at_5": 60, "mrr": 0.771},
            {"id": "keyword", "name": "Keywords only", "hits_at_5": 59, "mrr": 0.787},
        ],
    }
    table = extra_table(report)
    assert "| **The app** (used) | 60 of 63 | 0.771 |" in table
    assert "| Keywords only | 59 of 63 | 0.787 |" in table
    assert "a college server" in table and "quality only" in table
    reworded = {
        **report,
        "variants": [
            {"id": "app", "name": "The app", "hits_at_5": 47, "mrr": 0.467},
            {"id": "keyword", "name": "Keywords only", "hits_at_5": 27, "mrr": 0.26},
        ],
    }
    both = extra_table(report, reworded)
    assert "| **The app** (used) | 60 of 63 | 47 of 63 | 0.771 | 0.467 |" in both
    assert "| Keywords only | 59 of 63 | 27 of 63 | 0.787 | 0.260 |" in both
