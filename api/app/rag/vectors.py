"""ChromaDB collection holding one vector per chunk, with document_id/page metadata."""

from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.rag.types import ChunkRecord


class VectorStore:
    def __init__(self, path: Path | None, collection: str) -> None:
        settings = ChromaSettings(anonymized_telemetry=False)
        client = (
            chromadb.PersistentClient(path=str(path), settings=settings)
            if path
            else chromadb.EphemeralClient(settings=settings)
        )
        self._client = client
        self._collection = client.get_or_create_collection(
            collection, embedding_function=None, configuration={"hnsw": {"space": "cosine"}}
        )

    def add(self, records: list[ChunkRecord], embeddings: list[list[float]]) -> None:
        for start in range(0, len(records), 1000):
            batch = records[start : start + 1000]
            self._collection.add(
                ids=[r.id for r in batch],
                embeddings=embeddings[start : start + 1000],
                metadatas=[{"document_id": r.document_id, "page": r.page} for r in batch],
            )

    def query(
        self, embedding: list[float], k: int, document_ids: list[str] | None = None
    ) -> list[tuple[str, float]]:
        """Nearest chunk ids with cosine distance, optionally limited to some documents."""
        if document_ids is not None and not document_ids:
            return []
        where = {"document_id": {"$in": document_ids}} if document_ids else None
        result = self._collection.query(
            query_embeddings=[embedding], n_results=k, where=where, include=["distances"]
        )
        return list(zip(result["ids"][0], result["distances"][0], strict=True))

    def delete_document(self, document_id: str) -> None:
        self._collection.delete(where={"document_id": document_id})

    def count(self) -> int:
        return self._collection.count()

    def close(self) -> None:
        """Release the database files (the hosted copy deletes a visitor's folder afterwards)."""
        self._client.close()
