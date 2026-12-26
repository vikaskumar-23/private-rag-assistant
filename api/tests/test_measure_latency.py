from evals.measure_latency import TimedReranker, summary


class FakeReranker:
    def score(self, query: str, texts: list[str]) -> list[float]:
        return [float(len(t)) for t in texts]


def test_timed_reranker_passes_scores_through_and_records_time() -> None:
    timed = TimedReranker(FakeReranker())
    assert timed.score("q", ["a", "bbb"]) == [1.0, 3.0]
    assert timed.last_ms >= 0.0


def test_summary_is_empty_without_values() -> None:
    assert summary([]) == {}
    assert summary([100.0, 200.0, 300.0])["p50"] == 200
