from pathlib import Path

from app.rag.embed import Embedder, EmbeddingCache
from app.rag.types import ChunkRecord
from app.rag.vectors import VectorStore
from tests.fakes import FakeOllama, bag_of_words_vector


class RecordingOllama(FakeOllama):
    def __init__(self) -> None:
        super().__init__()
        self.inputs: list[list[str]] = []

    def embed(self, model, inputs, options=None):
        self.inputs.append(list(inputs))
        return super().embed(model, inputs, options)


def test_nomic_task_prefixes_are_applied() -> None:
    ollama = RecordingOllama()
    embedder = Embedder(ollama, "nomic-embed-text")
    embedder.embed_documents(["doc"])
    embedder.embed_query("q")
    embedder.embed_sentences(["s"])
    assert ollama.inputs == [["search_document: doc"], ["search_query: q"], ["clustering: s"]]


def test_mxbai_prefixes_queries_only() -> None:
    ollama = RecordingOllama()
    embedder = Embedder(ollama, "mxbai-embed-large")
    embedder.embed_documents(["doc"])
    embedder.embed_query("q")
    assert ollama.inputs == [
        ["doc"],
        ["Represent this sentence for searching relevant passages: q"],
    ]


def test_other_models_get_no_prefix() -> None:
    ollama = RecordingOllama()
    Embedder(ollama, "all-minilm").embed_documents(["doc"])
    assert ollama.inputs == [["doc"]]


def test_cache_avoids_repeat_calls_and_batches(tmp_path: Path) -> None:
    ollama = RecordingOllama()
    cache = EmbeddingCache(tmp_path / "cache.sqlite")
    embedder = Embedder(ollama, "nomic-embed-text", cache=cache, batch_size=2)

    first = embedder.embed_documents(["a", "b", "c"])
    second = Embedder(ollama, "nomic-embed-text", cache=cache).embed_documents(["c", "a"])

    assert [len(batch) for batch in ollama.inputs] == [2, 1]
    assert second[0] == first[2] and second[1] == first[0]
    assert all(abs(x - y) < 1e-6 for x, y in zip(first[0], bag_of_words_vector("a"), strict=True))


def _records(doc: str, texts: list[str]) -> list[ChunkRecord]:
    return [ChunkRecord(f"{doc}:1:{i}", doc, 1, i, t) for i, t in enumerate(texts)]


def test_vector_store_query_scope_and_delete(tmp_path: Path) -> None:
    store = VectorStore(tmp_path / "chroma", "chunks")
    cats = _records("cats", ["cats purr", "cats groom fur"])
    sql = _records("sql", ["sql index query"])
    for records in (cats, sql):
        store.add(records, [bag_of_words_vector(r.text) for r in records])

    query = bag_of_words_vector("index query")
    assert store.query(query, k=1)[0][0] == "sql:1:0"
    assert {cid for cid, _ in store.query(query, k=5, document_ids=["cats"])} == {
        "cats:1:0",
        "cats:1:1",
    }
    assert store.query(query, k=5, document_ids=[]) == []

    store.delete_document("sql")
    assert store.count() == 2
    assert all(cid.startswith("cats") for cid, _ in store.query(query, k=5))


def test_vector_store_persists_across_instances(tmp_path: Path) -> None:
    VectorStore(tmp_path / "chroma", "chunks").add(_records("d", ["x"]), [bag_of_words_vector("x")])
    assert VectorStore(tmp_path / "chroma", "chunks").count() == 1
