from pathlib import Path

import pytest

from app.config import RetrievalSettings
from app.rag.embed import Embedder
from app.rag.ingest import chunk_fixed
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


def _page_retriever(neighbours: int, page: str) -> tuple[Retriever, list[ChunkRecord]]:
    chunks = [
        ChunkRecord(f"doc:3:{i}", "doc", 3, i, text)
        for i, text in enumerate(chunk_fixed(page, 60, 15))
    ]
    other_page = ChunkRecord("doc:4:0", "doc", 4, 0, "The next page.")
    retriever = Retriever(None, None, _cfg(neighbours=neighbours), overlap=15)
    retriever.reload([*chunks, other_page])
    return retriever, chunks


def _found(chunk: ChunkRecord, score: float = 1.0) -> Passage:
    return Passage(chunk.id, chunk.document_id, chunk.page, chunk.text, score, score)


PAGE = " ".join(f"word{i} costs {i * 7} euro." for i in range(40))


def test_neighbours_extend_a_passage_without_repeating_the_overlap() -> None:
    retriever, chunks = _page_retriever(2, PAGE)
    [wide] = retriever.with_neighbours([_found(chunks[5])])
    assert wide.text in PAGE  # exactly the page's own words, so the source view can mark them
    assert wide.text.startswith(chunks[3].text) and wide.text.endswith(chunks[7].text)
    assert (wide.chunk_id, wide.page) == (chunks[5].id, 3)


REPEATING_PAGES = {
    "a table full of zeros": " ".join(["Costs 2026"] + ["0"] * 300),
    "a contents page": " ".join(f"{i} Part {i} . . . . . . . . . . . . {i}" for i in range(30)),
    "the same words again": "the cost of the cost of the whole cost of the plan " * 12,
    "words that end alike": "100 1 0 1 10 100 1 0 100 0 1 1 10 100 0 100 100 0 0 0 0 0 0 0 100 1",
    "long web addresses": " ".join(f"see https://example.org/{'report' * 4}/{i}" for i in range(9)),
    "text without spaces": "".join(chr(0x4E00 + i % 90) for i in range(400)),
}


@pytest.mark.parametrize("page", REPEATING_PAGES.values(), ids=REPEATING_PAGES.keys())
@pytest.mark.parametrize("reach", [1, 2])
def test_text_the_page_repeats_is_not_lost(page: str, reach: int) -> None:
    page = " ".join(page.split())
    retriever, chunks = _page_retriever(reach, page)
    for i, chunk in enumerate(chunks):
        [wide] = retriever.with_neighbours([_found(chunk)])
        assert wide.text in page
        near = chunks[max(0, i - reach) : i + reach + 1]
        assert wide.text.startswith(near[0].text) and wide.text.endswith(near[-1].text)
    whole = retriever.with_neighbours([_found(chunk) for chunk in chunks])
    assert [p.text for p in whole] == [page]


def test_a_missing_neighbour_is_skipped() -> None:
    retriever, chunks = _page_retriever(1, PAGE)
    retriever.reload([c for c in chunks if c.idx != 4])
    [wide] = retriever.with_neighbours([_found(chunks[5])])
    assert wide.text in PAGE
    assert wide.text.startswith(chunks[5].text) and wide.text.endswith(chunks[6].text)


def test_neighbours_stay_on_the_page_and_zero_changes_nothing() -> None:
    retriever, chunks = _page_retriever(2, PAGE)
    [first] = retriever.with_neighbours([_found(chunks[0])])
    assert first.text.startswith(chunks[0].text) and first.text in PAGE
    [last] = retriever.with_neighbours([_found(chunks[-1])])
    assert last.text.endswith(chunks[-1].text) and "next page" not in last.text
    off, _ = _page_retriever(0, PAGE)
    assert off.with_neighbours([_found(chunks[5])]) == [_found(chunks[5])]


def test_passages_that_touch_become_one_at_the_better_place() -> None:
    retriever, chunks = _page_retriever(1, PAGE)
    # 4 and 10 are apart; 7 with its neighbours (6 to 8) touches both (3 to 5 and 9 to 11)
    wide = retriever.with_neighbours([_found(chunks[i]) for i in (10, 4, 7)])
    assert [p.chunk_id for p in wide] == [chunks[10].id]
    assert wide[0].text in PAGE
    assert wide[0].text.startswith(chunks[3].text) and wide[0].text.endswith(chunks[11].text)
    apart = retriever.with_neighbours([_found(chunks[10]), _found(chunks[4])])
    assert [p.chunk_id for p in apart] == [chunks[10].id, chunks[4].id]
