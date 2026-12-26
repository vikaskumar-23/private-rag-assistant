"""Retrieval: vector search, BM25 keyword search and Reciprocal Rank Fusion."""

import re

import numpy as np
from rank_bm25 import BM25Okapi

from app.config import RetrievalSettings
from app.rag.embed import Embedder
from app.rag.types import ChunkRecord, Passage
from app.rag.vectors import VectorStore

_STOPWORD_TEXT = """
a an and are as at be by can do does for from has have how in is it its of on or that the this
to was what when where which who why will with
"""
_STOPWORDS = frozenset(_STOPWORD_TEXT.split())


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"\w+", text.lower()) if t not in _STOPWORDS]


class BM25Index:
    def __init__(self, chunks: list[ChunkRecord]) -> None:
        self._ids = [c.id for c in chunks]
        self._docs = np.array([c.document_id for c in chunks])
        self._bm25 = BM25Okapi([tokenize(c.text) for c in chunks]) if chunks else None

    def search(
        self, query: str, k: int, document_ids: list[str] | None = None
    ) -> list[tuple[str, float]]:
        if self._bm25 is None:
            return []
        scores = self._bm25.get_scores(tokenize(query))
        if document_ids is not None:
            scores = np.where(np.isin(self._docs, document_ids), scores, 0.0)
        top = np.argsort(-scores)[:k]
        return [(self._ids[i], float(scores[i])) for i in top if scores[i] > 0]


def rrf_fuse(rankings: list[list[str]], k: int) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion: score(d) = sum over lists of 1 / (k + rank of d), rank from 1."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)


class Retriever:
    def __init__(
        self,
        store: VectorStore,
        embedder: Embedder,
        cfg: RetrievalSettings,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.cfg = cfg
        self._chunks: dict[str, ChunkRecord] = {}
        self._bm25 = BM25Index([])

    def reload(self, chunks: list[ChunkRecord]) -> None:
        """Rebuild the keyword index and chunk lookup (after an upload or delete)."""
        self._chunks, self._bm25 = {c.id: c for c in chunks}, BM25Index(chunks)

    def retrieve(self, query: str, document_ids: list[str] | None) -> list[Passage]:
        chunks, bm25 = self._chunks, self._bm25
        if self.cfg.mode == "keyword":  # a baseline in the evaluation; the app uses hybrid
            ranked = bm25.search(query, self.cfg.k_bm25, document_ids)
        else:
            vector_hits = self.store.query(
                self.embedder.embed_query(query), self.cfg.k_vector, document_ids
            )
            if self.cfg.mode == "vector":
                ranked = [(cid, 1.0 - distance) for cid, distance in vector_hits]
            else:
                keyword_hits = bm25.search(query, self.cfg.k_bm25, document_ids)
                ranked = rrf_fuse(
                    [[cid for cid, _ in vector_hits], [cid for cid, _ in keyword_hits]],
                    self.cfg.rrf_k,
                )
        # Vectors whose chunk row is gone (deleted document) are skipped.
        passages = [
            Passage(cid, c.document_id, c.page, c.text, score)
            for cid, score in ranked
            if (c := chunks.get(cid)) is not None
        ]
        return passages[: self.cfg.top_k]
