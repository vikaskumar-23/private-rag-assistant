"""Stand-ins for the Ollama client, re-ranker and transcriber that call the GPU worker.

The web function has no models; AppState.create accepts these objects, so the app code is the
same as on a laptop. Nothing here wakes the worker except a real model call or start().
"""

import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from app.rag.llm import ModelInfo, StreamPart


class WorkerStatus:
    """Whether the GPU worker is awake, without asking it (asking would wake it).

    The worker stays up for `idle_s` after its last call, then scales to zero."""

    def __init__(self, worker: Any, idle_s: float = 120, clock: Callable[[], float] = time.time):
        self.worker, self.idle_s, self.clock = worker, idle_s, clock
        self.last_used = -1e18
        self.starting: Any = None
        self.started_at = 0.0

    def used(self) -> None:
        self.last_used = self.clock()

    def start(self) -> None:
        """Ask the worker to boot, without holding a request open while it does."""
        if self.state() == "asleep" and self.starting is None:
            self.started_at = self.clock()
            self.starting = self.worker.ping.spawn()

    def state(self) -> str:
        if self.starting is not None:
            try:
                self.starting.get(timeout=0)
            except TimeoutError:
                return "starting"
            except Exception:
                self.starting = None
                return "asleep"
            self.starting = None
            self.used()
        return "ready" if self.clock() - self.last_used < self.idle_s else "asleep"


class RemoteOllama:
    def __init__(self, worker: Any, status: WorkerStatus, models: list[ModelInfo] | None = None):
        self.worker, self.status = worker, status
        self.models = models or []  # known at build time: listing them must not wake the GPU

    def is_up(self) -> bool:
        return self.status.state() == "ready"

    def list_models(self) -> list[ModelInfo]:
        return self.models

    def chat_stream(
        self, model: str, messages: list[dict[str, Any]], options: dict[str, Any] | None = None
    ) -> Iterator[StreamPart]:
        for content, done, stats in self.worker.chat_stream.remote_gen(model, messages, options):
            yield StreamPart(content, done, stats)
        self.status.used()

    def chat(self, model: str, messages: list[dict[str, Any]], **kwargs: Any) -> str:
        reply = self.worker.chat.remote(
            model, messages, kwargs.get("options"), kwargs.get("format")
        )
        self.status.used()
        return reply

    def embed(
        self, model: str, inputs: list[str], options: dict[str, Any] | None = None
    ) -> list[list[float]]:
        vectors = self.worker.embed.remote(model, inputs, options)
        self.status.used()
        return vectors


class RemoteReranker:
    def __init__(self, worker: Any) -> None:
        self.worker = worker

    def score(self, query: str, texts: list[str]) -> list[float]:
        return self.worker.rerank.remote(query, texts)


class RemoteTranscriber:
    def __init__(self, worker: Any) -> None:
        self.worker = worker

    def transcribe(self, path: str) -> dict[str, Any]:
        return self.worker.transcribe.remote(Path(path).read_bytes(), Path(path).name)
