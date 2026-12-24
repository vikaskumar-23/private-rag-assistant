from pathlib import Path

import pytest

from app.config import RetrievalSettings
from app.rag.embed import Embedder
from app.rag.retrieve import BM25Index, Reranker, Retriever, rrf_fuse, should_refuse, tokenize
from app.rag.types import ChunkRecord, Passage
from app.rag.vectors import VectorStore
from tests.fakes import FakeOllama, FakeReranker, bag_of_words_vector

CHUNKS = [
    ChunkRecord("pol:4:0", "pol", 4, 0, "The notice period for resignation is 30 days."),
    ChunkRecord("pol:5:0", "pol", 5, 0, "During probation the notice period is 15 days."),
    ChunkRecord("lab:1:0", "lab", 1, 0, "Wear goggles in the chemistry lab at all times."),
    ChunkRecord("lab:2:0", "lab", 2, 0, "Form LAB-7 must be signed before using the furnace."),
]


def _cfg(**overrides) -> RetrievalSettings:
    values = dict(
        mode="hybrid",
        k_vector=3,
        k_bm25=3,
        rrf_k=60,
        top_k=2,
        rerank=False,
        reranker_model="unused",
        refusal_threshold=None,
    )
    return RetrievalSettings(**{**values, **overrides})


def _retriever(tmp_path: Path, reranker=None, **cfg) -> Retriever:
    store = VectorStore(tmp_path / "chroma", "chunks")
    store.add(CHUNKS, [bag_of_words_vector(c.text) for c in CHUNKS])
    retriever = Retriever(store, Embedder(FakeOllama(), "fake"), _cfg(**cfg), reranker)
    retriever.reload(CHUNKS)
    return retriever


def test_tokenize_keeps_codes_and_drops_stopwords() -> None:
    assert tokenize("The Form LAB-7 and pg_stat_activity!") == [
        "form",
        "lab",
        "7",
        "pg_stat_activity",
    ]


def test_bm25_finds_exact_terms_within_scope() -> None:
    index = BM25Index(CHUNKS)
    assert index.search("LAB-7 form", k=1)[0][0] == "lab:2:0"
    assert index.search("LAB-7 form", k=5, document_ids=["pol"]) == []
    assert BM25Index([]).search("anything", k=5) == []


def test_rrf_fuse_rewards_agreement() -> None:
    fused = rrf_fuse([["a", "b", "c"], ["b", "c", "d"]], k=60)
    assert [doc for doc, _ in fused] == ["b", "c", "a", "d"]
    assert fused[0][1] == pytest.approx(1 / 62 + 1 / 61)


def test_hybrid_retrieval_returns_passages_with_pages(tmp_path: Path) -> None:
    passages = _retriever(tmp_path).retrieve("notice period resignation", document_ids=None)
    assert passages[0].chunk_id == "pol:4:0"
    assert (passages[0].document_id, passages[0].page) == ("pol", 4)
    assert len(passages) == 2


def test_vector_mode_ignores_bm25(tmp_path: Path) -> None:
    retriever = _retriever(tmp_path, mode="vector", top_k=4, k_vector=4)
    passages = retriever.retrieve("goggles", document_ids=None)
    assert passages[0].chunk_id == "lab:1:0"


def test_scope_limits_both_searches(tmp_path: Path) -> None:
    passages = _retriever(tmp_path).retrieve("notice period", document_ids=["lab"])
    assert passages and all(p.document_id == "lab" for p in passages)
    assert _retriever(tmp_path / "x").retrieve("notice", document_ids=[]) == []


def test_reranker_reorders_and_sets_scores(tmp_path: Path) -> None:
    retriever = _retriever(tmp_path, reranker=FakeReranker(), rerank=True, top_k=1)
    (best,) = retriever.retrieve("probation notice period days", document_ids=None)
    assert best.chunk_id == "pol:5:0"
    assert best.rerank_score == 4.0


def test_chunks_of_deleted_documents_never_come_back(tmp_path: Path) -> None:
    retriever = _retriever(tmp_path)
    retriever.reload([c for c in CHUNKS if c.document_id != "pol"])  # vectors still in Chroma
    passages = retriever.retrieve("notice period resignation", document_ids=None)
    assert all(p.document_id == "lab" for p in passages)


def _passage(rerank_score: float | None) -> Passage:
    return Passage("c", "d", 1, "t", score=0.5, rerank_score=rerank_score)


def test_should_refuse() -> None:
    assert should_refuse([], threshold=None) is True
    assert should_refuse([_passage(0.1)], threshold=None) is False
    assert should_refuse([_passage(-2.0)], threshold=-1.0) is True
    assert should_refuse([_passage(-1.0)], threshold=-1.0) is False
    assert should_refuse([_passage(None)], threshold=-1.0) is False


def test_keyword_mode_uses_bm25_only(tmp_path: Path) -> None:
    class NoEmbed(FakeOllama):
        def embed(self, *args, **kwargs):
            raise AssertionError("keyword mode must not embed the query")

    store = VectorStore(tmp_path / "chroma", "chunks")
    store.add(CHUNKS, [bag_of_words_vector(c.text) for c in CHUNKS])
    retriever = Retriever(store, Embedder(NoEmbed(), "fake"), _cfg(mode="keyword"))
    retriever.reload(CHUNKS)
    passages = retriever.retrieve("LAB-7 furnace", None)
    assert passages[0].chunk_id == "lab:2:0"


def test_reranker_runs_on_the_cpu_unless_told_otherwise() -> None:
    assert Reranker("m").device == "cpu"
    assert Reranker("m", device="cuda").device == "cuda"
