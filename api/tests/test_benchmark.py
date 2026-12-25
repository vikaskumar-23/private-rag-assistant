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


def test_verdict_key_covers_everything_the_judge_sees() -> None:
    from evals.benchmark_models import verdict_key

    messages = [{"role": "user", "content": "question, passages, reference, answer"}]
    base = verdict_key("judge:q8", {"temperature": 0}, messages)
    assert base == verdict_key("judge:q8", {"temperature": 0}, [dict(m) for m in messages])
    changed = [{"role": "user", "content": "question, other passages, reference, answer"}]
    assert base != verdict_key("judge:q8", {"temperature": 0}, changed)
    assert base != verdict_key("other-judge", {"temperature": 0}, messages)
    assert base != verdict_key("judge:q8", {"temperature": 0.7}, messages)
