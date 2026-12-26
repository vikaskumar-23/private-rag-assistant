from app.config import load_settings
from app.rag.embed import Embedder
from app.rag.prompt import NOT_FOUND
from evals.common import build_index, make_retriever
from evals.run_answers import answer_one
from tests.fakes import FakeOllama, FakeReranker

CORPUS = {"policy.pdf": ["The notice period for resignation is 30 days.", "Leave rules."]}
QUESTION = {
    "id": "q1",
    "question": "notice period resignation",
    "type": "fact",
    "answer": "30 days",
    "gold": [{"doc": "policy.pdf", "page": 1}],
}


def _retriever(threshold: float | None):
    settings = load_settings()
    embedder = Embedder(FakeOllama(), "fake")
    store, chunks = build_index(CORPUS, settings.chunking, embedder)
    cfg = settings.retrieval.model_copy(update={"refusal_threshold": threshold})
    return make_retriever(store, chunks, embedder, cfg, FakeReranker())


def test_answer_one_calls_the_model_and_records_citations() -> None:
    ollama = FakeOllama(reply="It is 30 days [1].")
    item, passages = answer_one(_retriever(None), ollama, "m", QUESTION, {})
    assert item["answer"] == "It is 30 days [1]."
    assert item["refused"] is False and item["refused_before_model"] is False
    assert item["citations"] == [{"n": 1, "doc": "policy.pdf", "page": 1}]
    assert item["gold_rank"] == 1 and len(passages) == 2
    assert item["latency_ms"] > 0


def test_answer_one_refuses_before_the_model_below_threshold() -> None:
    ollama = FakeOllama()
    item, _ = answer_one(_retriever(100.0), ollama, "m", QUESTION, {})
    assert item["answer"] == NOT_FOUND
    assert item["refused"] is True and item["refused_before_model"] is True
    assert ollama.chat_calls == []
