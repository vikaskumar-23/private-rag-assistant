"""Embeddings through Ollama, with an optional on-disk cache keyed by model + text."""

import hashlib
import sqlite3
import threading
from pathlib import Path
from typing import Any

import numpy as np

# nomic-embed-text was trained with task prefixes; without them retrieval quality drops.
_NOMIC_PREFIXES = {
    "document": "search_document: ",
    "query": "search_query: ",
    "sentence": "clustering: ",
}
# mxbai-embed-large expects an instruction on queries only (model card).
_MXBAI_PREFIXES = {
    "document": "",
    "query": "Represent this sentence for searching relevant passages: ",
    "sentence": "",
}


class EmbeddingCache:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()  # one connection, used from several request threads
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, v BLOB)")

    def get_many(self, keys: list[str]) -> dict[str, list[float]]:
        found: dict[str, list[float]] = {}
        for start in range(0, len(keys), 500):
            batch = keys[start : start + 500]
            marks = ",".join("?" * len(batch))
            sql = f"SELECT key, v FROM vectors WHERE key IN ({marks})"
            with self._lock:
                rows = self._conn.execute(sql, batch).fetchall()
            found.update({k: np.frombuffer(v, dtype=np.float32).tolist() for k, v in rows})
        return found

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def put_many(self, items: dict[str, list[float]]) -> None:
        rows = [(k, np.asarray(v, dtype=np.float32).tobytes()) for k, v in items.items()]
        with self._lock:
            self._conn.executemany("INSERT OR REPLACE INTO vectors VALUES (?, ?)", rows)


class Embedder:
    def __init__(
        self,
        client: Any,
        model: str,
        cache: EmbeddingCache | None = None,
        batch_size: int = 64,
        options: dict[str, Any] | None = None,
    ) -> None:
        self.client = client
        self.model = model
        self.cache = cache
        self.batch_size = batch_size
        self.options = options

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "document")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "query")[0]

    def embed_sentences(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "sentence")

    def _embed(self, texts: list[str], task: str) -> list[list[float]]:
        prefixes = (
            _NOMIC_PREFIXES
            if "nomic" in self.model
            else _MXBAI_PREFIXES
            if "mxbai" in self.model
            else {}
        )
        prefix = prefixes.get(task, "")
        inputs = [prefix + t for t in texts]
        key_of = {t: hashlib.sha256(f"{self.model}\n{t}".encode()).hexdigest() for t in inputs}
        keys = [key_of[t] for t in inputs]
        known = self.cache.get_many(keys) if self.cache else {}
        missing = [t for t, k in key_of.items() if k not in known]
        fresh: dict[str, list[float]] = {}
        for start in range(0, len(missing), self.batch_size):
            batch = missing[start : start + self.batch_size]
            vectors = self.client.embed(self.model, batch, self.options)
            fresh.update({key_of[t]: v for t, v in zip(batch, vectors, strict=True)})
        if self.cache and fresh:
            self.cache.put_many(fresh)
        known.update(fresh)
        return [known[k] for k in keys]
