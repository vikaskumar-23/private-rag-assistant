"""Retrieval: vector search, BM25 keyword search, Reciprocal Rank Fusion, cross-encoder rerank."""

import re
import threading
from dataclasses import replace
from typing import Any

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


class Reranker:
    """Cross-encoder that scores (query, passage) pairs; loaded on first use.

    The app keeps it on the CPU so the chat model has the GPU to itself; evaluations on a
    server may pass device="cuda"."""

    def __init__(self, model_name: str, device: str = "cpu") -> None:
        self.model_name = model_name
        self.device = device
        self._model: Any = None
        self._lock = threading.Lock()

    def score(self, query: str, texts: list[str]) -> list[float]:
        with self._lock:
            if self._model is None:
                from sentence_transformers import CrossEncoder

                self._model = CrossEncoder(self.model_name, device=self.device)
            # Inside the lock: the tokenizer is not safe to use from two threads at once.
            return [float(s) for s in self._model.predict([(query, t) for t in texts])]


class Retriever:
    def __init__(
        self,
        store: VectorStore,
        embedder: Embedder,
        cfg: RetrievalSettings,
        reranker: Any = None,
        overlap: int = 0,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.cfg = cfg
        self.reranker = reranker
        self.overlap = overlap  # chunking.overlap, for with_neighbours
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
        if self.cfg.rerank and self.reranker is not None and passages:
            scores = self.reranker.score(query, [p.text for p in passages])
            ranked_pairs = sorted(zip(passages, scores, strict=True), key=lambda ps: -ps[1])
            passages = [replace(p, rerank_score=s) for p, s in ranked_pairs]
        return passages[: self.cfg.top_k]

    def with_neighbours(self, passages: list[Passage]) -> list[Passage]:
        """The text the model reads: each passage with the chunks around it on the same page.

        Small chunks are found well but often cut a table or an explanation in half. Passages
        that touch become one, at the place of the better one, so no text is sent twice."""
        reach, chunks = self.cfg.neighbours, self._chunks
        if not reach:
            return passages
        spans: list[tuple[Passage, set[int]]] = []
        for passage in passages:
            prefix, idx = passage.chunk_id.rsplit(":", 1)
            wanted = range(int(idx) - reach, int(idx) + reach + 1)
            near = {i for i in wanted if f"{prefix}:{i}" in chunks} | {int(idx)}
            same_page = [s for s in spans if s[0].chunk_id.rsplit(":", 1)[0] == prefix]
            touching = [s for s in same_page if any({i - 1, i, i + 1} & s[1] for i in near)]
            if not touching:
                spans.append((passage, near))
                continue
            for other in touching[1:]:  # this passage closes the gap between two earlier ones
                touching[0][1].update(other[1])
                spans.remove(other)
            touching[0][1].update(near)
        return [
            replace(p, text=_join([_text(chunks, p, i) for i in sorted(idxs)], self.overlap))
            for p, idxs in spans
        ]


def _text(chunks: dict[str, ChunkRecord], passage: Passage, idx: int) -> str:
    chunk = chunks.get(f"{passage.chunk_id.rsplit(':', 1)[0]}:{idx}")
    return chunk.text if chunk else passage.text


def _join(texts: list[str], overlap: int) -> str:
    """Neighbouring chunks as one text; the words they share at the cut are kept once.

    Chunks share fewer than `overlap` characters. A longer match is text the page itself repeats."""
    joined = texts[0]
    for text in texts[1:]:
        shared = next(
            (
                n
                for n in range(min(len(joined), len(text), overlap - 1), 0, -1)
                if joined.endswith(text[:n]) and joined[-n - 1 : -n] in ("", " ")
            ),
            0,
        )
        # Chinese or Japanese has no spaces, so it is cut inside the text. A long web address also
        # has none near the cut, but it ends at a space.
        spaced = " " in joined[-overlap:] or joined[-1].isascii()
        gap = " " if spaced and not shared else ""
        joined += gap + text[shared:]
    return joined


def should_refuse(passages: list[Passage], threshold: float | None) -> bool:
    """Refuse before calling the model when nothing relevant was retrieved."""
    if not passages:
        return True
    best = passages[0].rerank_score
    return threshold is not None and best is not None and best < threshold
