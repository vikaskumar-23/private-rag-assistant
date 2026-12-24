import pytest

from evals.benchmark_models import gpu_share, summarise_runs


def test_summarise_runs_uses_ollama_eval_rate_and_client_timings() -> None:
    runs = [
        {"ttft_ms": 100.0, "total_ms": 2000.0, "stats": {"eval_count": 100, "eval_duration": 2e9}},
        {"ttft_ms": 300.0, "total_ms": 4000.0, "stats": {"eval_count": 120, "eval_duration": 2e9}},
        {"ttft_ms": 200.0, "total_ms": 3000.0, "stats": {"eval_count": 80, "eval_duration": 2e9}},
    ]
    s = summarise_runs(runs)
    assert s["tokens_per_s"] == pytest.approx(50.0)  # median of 50, 60, 40
    assert s["ttft_ms_p50"] == 200.0
    assert s["total_ms_p50"] == 3000.0
    assert 200.0 < s["ttft_ms_p95"] <= 300.0


def test_gpu_share_from_ollama_ps() -> None:
    assert gpu_share({"size": 4_000_000_000, "size_vram": 3_000_000_000}) == 0.75
    assert gpu_share({"size": 0, "size_vram": 0}) == 0.0


def test_verdict_key_depends_on_answer_question_judge_and_context_only() -> None:
    from evals.benchmark_models import verdict_key

    base = verdict_key("judge:q8", "q001", "The answer [1].", {"top_k": 5})
    assert base == verdict_key("judge:q8", "q001", "The answer [1].", {"top_k": 5})
    assert base != verdict_key("judge:q8", "q001", "Another answer.", {"top_k": 5})
    assert base != verdict_key("judge:q8", "q002", "The answer [1].", {"top_k": 5})
    assert base != verdict_key("other-judge", "q001", "The answer [1].", {"top_k": 5})
    assert base != verdict_key("judge:q8", "q001", "The answer [1].", {"top_k": 3})
