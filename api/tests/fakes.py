"""Test doubles for the Ollama client and the speech model."""

import hashlib
import math
import re
from collections.abc import Iterator
from typing import Any

from app.rag.llm import ModelInfo, OllamaError, StreamPart

DIM = 64


def bag_of_words_vector(text: str) -> list[float]:
    """Deterministic embedding: hashed word counts, L2-normalised (similar words -> similar)."""
    vec = [0.0] * DIM
    for word in re.findall(r"\w+", text.lower()):
        if word in {"search_document", "search_query"}:
            continue
        vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class FakeOllama:
    base_url = "http://fake-ollama"

    def __init__(self, reply: str = "Hello there.", up: bool = True) -> None:
        self.reply = reply
        self.up = up
        self.fail_after: int | None = None
        self.error: str | None = None
        self.chat_calls: list[dict[str, Any]] = []
        self.embed_calls = 0

    def is_up(self) -> bool:
        return self.up

    def list_models(self) -> list[ModelInfo]:
        return [
            ModelInfo("qwen3.5:4b-q4_K_M", 3, "4B", "Q4_K_M", vision=True, embedding=False),
            ModelInfo("llama3.2:3b-instruct-q4_K_M", 2, "3B", "Q4_K_M", False, False),
            ModelInfo("nomic-embed-text:latest", 1, "137M", "F16", False, embedding=True),
        ]

    def chat_stream(
        self, model: str, messages: list[dict[str, Any]], *, options: dict | None = None
    ) -> Iterator[StreamPart]:
        self.chat_calls.append({"model": model, "messages": messages, "options": options})
        if self.error and self.fail_after is None:
            raise OllamaError(self.error)
        words = re.findall(r"\S+\s*", self.reply)
        for i, word in enumerate(words):
            if self.fail_after is not None and i == self.fail_after:
                raise OllamaError(self.error or "boom")
            yield StreamPart(word)
        yield StreamPart("", done=True, stats={"eval_count": len(words), "eval_duration": 1})

    def chat(
        self, model: str, messages: list[dict[str, Any]], *, options: dict | None = None
    ) -> str:
        parts = self.chat_stream(model, messages, options=options)
        return "".join(p.content for p in parts)

    def embed(
        self, model: str, inputs: list[str], options: dict | None = None
    ) -> list[list[float]]:
        self.embed_calls += 1
        return [bag_of_words_vector(t) for t in inputs]


class FakeTranscriber:
    def __init__(self, text: str = "what is the notice period") -> None:
        self.text = text

    def transcribe(self, path: str) -> dict[str, Any]:
        return {"text": self.text, "language": "en", "duration_s": 1.5}


class FakeReranker:
    """Scores a passage by how many query words it contains."""

    def score(self, query: str, texts: list[str]) -> list[float]:
        words = set(re.findall(r"\w+", query.lower()))
        return [float(len(words & set(re.findall(r"\w+", t.lower())))) for t in texts]
