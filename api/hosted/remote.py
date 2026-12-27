"""Stand-ins for the Ollama client, re-ranker and transcriber that call the GPU worker.

The web function has no models; AppState.create accepts these objects, so the app code is the
same as on a laptop. Nothing here wakes the worker except a real model call or start().
"""

import threading
import time
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

from app.rag.llm import ModelInfo, OllamaError, StreamPart


def gpu_seconds_per_day(day: date) -> float:
    """60 GPU minutes a day until 31 Dec 2026 (that month's credit is mostly unused), then 25."""
    return 60 * 60 if day <= date(2026, 12, 31) else 25 * 60


class GpuLimitError(OllamaError):
    """The GPU worker has been awake for its daily limit."""


class WorkerStatus:
    """Whether the GPU worker is awake, without asking it (asking would wake it), and how long it
    was awake today.

    The worker stays up for `idle_s` after its last call, then scales to zero. With a budget, every
    start books its idle tail at once and each awake spell adds its working time; once today's
    total reaches `limit_s`, no call is sent until the next day (UTC)."""

    def __init__(
        self,
        worker: Any,
        idle_s: float = 120,
        clock: Callable[[], float] = time.time,
        budget: Any = None,  # AccountStore: gpu_today() and add_gpu()
        limit_s: float | Callable[[], float] = float("inf"),  # a function: may change by date
    ):
        self.worker, self.idle_s, self.clock = worker, idle_s, clock
        self.budget = budget
        self.limit_s = limit_s if callable(limit_s) else lambda: limit_s
        self.last_used = -1e18
        self.starting: Any = None
        self.started_at = 0.0
        self.spell_start: float | None = None
        self.gpu = ""
        # Many requests poll and start the worker at once; without this it starts, and is paid
        # for, twice. Re-entrant because start() calls wake() and wake() calls state().
        self._lock = threading.RLock()

    def used(self) -> None:
        self.last_used = self.clock()

    def spent_s(self) -> float:
        booked = self.budget.gpu_today()[0] if self.budget else 0.0
        if self.spell_start is None:
            return booked
        end = self.last_used if self.state() == "asleep" else self.clock()
        return booked + max(0.0, end - self.spell_start)

    def over_limit(self) -> bool:
        return self.spent_s() >= self.limit_s()

    def wake(self) -> None:
        """Call before sending the worker anything; raises GpuLimitError past today's limit."""
        with self._lock:
            if self.state() == "asleep" and self.starting is None:
                if self.spell_start is not None and self.budget:  # close the last awake spell
                    self.budget.add_gpu(max(0.0, self.last_used - self.spell_start))
                self.spell_start = None
                if self.over_limit():
                    raise GpuLimitError(self._limit_message())
                self.spell_start = self.started_at = self.clock()
                if self.budget:
                    self.budget.add_gpu(self.idle_s, start=True)
            elif self.over_limit():
                raise GpuLimitError(self._limit_message())

    def _limit_message(self) -> str:
        minutes = round(self.limit_s() / 60)
        return (
            f"The GPU has been on for its {minutes} minutes today, the most this free copy allows."
            " Answers return at 5:30 am India time (midnight UTC)."
        )

    def start(self) -> None:
        """Ask the worker to boot, without holding a request open while it does."""
        with self._lock:
            if self.state() == "asleep" and self.starting is None:
                self.wake()
                self.starting = self.worker.ping.spawn()

    def state(self) -> str:
        with self._lock:
            if self.starting is not None:
                try:
                    gpu = self.starting.get(timeout=0)
                except Exception as exc:
                    # Modal raises its own TimeoutError, which is not the built-in one.
                    if type(exc).__name__ == "TimeoutError":
                        return "starting"
                    self.starting = None
                    return "asleep"
                self.starting = None
                self.gpu = gpu if isinstance(gpu, str) else ""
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
        self.status.wake()
        for content, done, stats in self.worker.chat_stream.remote_gen(model, messages, options):
            yield StreamPart(content, done, stats)
        self.status.used()

    def chat(self, model: str, messages: list[dict[str, Any]], **kwargs: Any) -> str:
        self.status.wake()
        reply = self.worker.chat.remote(
            model, messages, kwargs.get("options"), kwargs.get("format")
        )
        self.status.used()
        return reply

    def embed(
        self, model: str, inputs: list[str], options: dict[str, Any] | None = None
    ) -> list[list[float]]:
        self.status.wake()
        vectors = self.worker.embed.remote(model, inputs, options)
        self.status.used()
        return vectors


class RemoteReranker:
    def __init__(self, worker: Any, status: WorkerStatus) -> None:
        self.worker, self.status = worker, status

    def score(self, query: str, texts: list[str]) -> list[float]:
        self.status.wake()
        scores = self.worker.rerank.remote(query, texts)
        self.status.used()
        return scores


class RemoteTranscriber:
    def __init__(self, worker: Any, status: WorkerStatus) -> None:
        self.worker, self.status = worker, status

    def transcribe(self, path: str) -> dict[str, Any]:
        self.status.wake()
        text = self.worker.transcribe.remote(Path(path).read_bytes(), Path(path).name)
        self.status.used()
        return text
