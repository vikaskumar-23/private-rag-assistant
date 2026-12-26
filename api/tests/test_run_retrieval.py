from app.config import load_settings
from app.rag.embed import Embedder
from evals.common import build_index, make_retriever
from evals.run_retrieval import best_chunking, evaluate, summarise
from tests.fakes import FakeOllama, FakeReranker

QUESTIONS = [
    {
        "id": "q1",
        "question": "notice period resignation",
        "type": "fact",
        "gold": [{"doc": "policy.pdf", "page": 1}],
    },
    {
        "id": "q2",
        "question": "goggles chemistry lab",
        "type": "exact",
        "gold": [{"doc": "lab.pdf", "page": 2}],
    },
]
CORPUS = {
    "policy.pdf": ["The notice period for resignation is 30 days.", "Leave rules for staff."],
    "lab.pdf": ["Form LAB-7 is required for the furnace.", "Wear goggles in the chemistry lab."],
}


def test_best_chunking_prefers_hit_rate_then_mrr() -> None:
    fixed = {"chunking": "fixed", "hit_at_5": 0.8, "mrr": 0.5}
    semantic = {"chunking": "semantic", "hit_at_5": 0.8, "mrr": 0.6}
    assert best_chunking([fixed, semantic]) == "semantic"
    assert best_chunking([{**fixed, "hit_at_5": 0.9}, semantic]) == "fixed"


def test_summarise_reports_overall_and_per_type() -> None:
    summary = summarise(QUESTIONS, ranks=[1, None], latencies_ms=[10.0, 30.0])
    assert summary["hit_at_1"] == 0.5 and summary["hit_at_5"] == 0.5
    assert summary["latency_ms_p50"] == 20.0
    assert summary["by_type"]["fact"] == {"n": 1, "hit_at_5": 1.0, "mrr": 1.0}
    assert summary["by_type"]["exact"]["hit_at_5"] == 0.0


def test_evaluate_finds_gold_pages_on_a_tiny_corpus() -> None:
    settings = load_settings()
    embedder = Embedder(FakeOllama(), "fake")
    store, chunks = build_index(CORPUS, settings.chunking, embedder)
    cfg = settings.retrieval.model_copy(update={"top_k": 10, "rerank": True})
    retriever = make_retriever(store, chunks, embedder, cfg, FakeReranker())

    result = evaluate(retriever, QUESTIONS)

    assert result["ranks"] == [1, 1]
    assert len(result["top_scores"]) == 2 and all(s is not None for s in result["top_scores"])
