"""Plain data types shared by ingestion, retrieval and the chat service."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkRecord:
    id: str
    document_id: str
    page: int
    idx: int
    text: str


@dataclass(frozen=True)
class Passage:
    chunk_id: str
    document_id: str
    page: int
    text: str
    score: float
    rerank_score: float | None = None
