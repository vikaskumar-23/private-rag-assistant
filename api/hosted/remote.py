"""Stand-ins for the Ollama client, re-ranker and transcriber that call the GPU worker.

The web function has no models; AppState.create accepts these objects, so the app code is the
same as on a laptop. Nothing here wakes the worker except a real model call or start().
"""

import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request

from app.rag.llm import ModelInfo, OllamaError, StreamPart

log = logging.getLogger(__name__)


def gpu_seconds_per_day(day: date) -> float:
    """60 GPU minutes a day until 31 Dec 2026 (that month's credit is mostly unused), then 25."""
    return 60 * 60 if day <= date(2026, 12, 31) else 25 * 60


# Modal bills more for a start than the app sees. Measured on its bill of 27 Dec 2026: 81 s more for
# a start that nobody used (its boot was never booked), 33 s more for one with questions.
GPU_TAIL_S = 33.0  # on top of the idle minute
GPU_BOOT_S = 48.0  # the rest of the 81 s


class GpuLimitError(OllamaError):
    """The GPU worker has been awake for its daily limit."""


class WorkerStatus:
    """Whether the GPU worker is awake, without asking it (asking would wake it), and how long it
    was awake today.

    The worker stays up for `idle_s` after its last call, then scales to zero. With a budget, every
    start books its boot and idle tail at once (`start_s`), because this process may end before the
    worker does. The working time after the boot is added as calls end. Once today's total reaches
    `limit_s`, no call is sent until the next day (UTC)."""

    def __init__(
        self,
        worker: Any,
        idle_s: float = 120,
        clock: Callable[[], float] = time.time,
        budget: Any = None,  # AccountStore: gpu_today() and add_gpu()
        limit_s: float | Callable[[], float] = float("inf"),  # a function: may change by date
        boot_s: float = 0,
        tail_s: float = 0,
    ):
        self.worker, self.idle_s, self.clock = worker, idle_s, clock
        self.boot_s, self.start_s = boot_s, boot_s + idle_s + tail_s
        self.budget = budget
        self.limit_s = limit_s if callable(limit_s) else lambda: limit_s
        self.last_used = -1e18
        self.calls = 0  # sent to the worker and not finished
        self.starting: Any = None
        self.started_at = 0.0
        self.spell_start: float | None = None
        self.gpu = ""
        # Many requests poll and start the worker at once; without this it starts, and is paid
        # for, twice. Re-entrant because start() calls wake() and wake() calls state().
        self._lock = threading.RLock()

    def used(self) -> None:
        self.last_used = self.clock()

    @contextmanager
    def call(self) -> Iterator[None]:
        """Around everything sent to the worker: it is awake until the call ends, also when the
        call fails or its reader leaves. Raises GpuLimitError past today's limit."""
        with self._lock:
            self.wake()
            self.calls += 1
        try:
            yield
        finally:
            with self._lock:
                self.calls -= 1
                self.used()
                if not self.calls and self.budget and self.spell_start is not None:
                    # Now, not at the next start: this process may have ended by then.
                    self.budget.add_gpu(max(0.0, self.last_used - self.spell_start))
                    self.spell_start = max(self.spell_start, self.last_used)

    def spent_s(self) -> float:
        booked = self.budget.gpu_today()[0] if self.budget else 0.0
        if self.spell_start is None:
            return booked
        end = self.last_used if self.state() == "asleep" else self.clock()
        return booked + max(0.0, end - self.spell_start)

    def over_limit(self) -> bool:
        return self.spent_s() >= self.limit_s()

    def wake(self) -> None:
        """Book a start if the worker is asleep; raises GpuLimitError past today's limit."""
        with self._lock:
            if self.state() == "asleep" and self.starting is None:
                # Close the last awake spell; forget it first, so an error cannot book it twice.
                begun, self.spell_start = self.spell_start, None
                if begun is not None and self.budget:
                    self.budget.add_gpu(max(0.0, self.last_used - begun))
                if self.over_limit():
                    raise GpuLimitError(self._limit_message())
                self.started_at = self.clock()
                self.spell_start = self.started_at + self.boot_s  # the boot is booked here
                if self.budget:
                    self.budget.add_gpu(self.start_s, start=True)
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
            if self.clock() - self.last_used < self.idle_s:
                return "ready"
            if self.calls:  # a cold worker boots inside its first call
                return "ready" if self.last_used >= self.started_at else "starting"
            return "asleep"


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
        answer_id = uuid.uuid4().hex
        with self.status.call():
            try:
                for part in self.worker.chat_stream.remote_gen(model, messages, options, answer_id):
                    self.status.used()
                    yield StreamPart(*part)
            except GeneratorExit:  # Stop, or the page was closed
                # Modal does not end a generator that nobody reads: it would write to its end.
                try:
                    self.worker.stop_chat.spawn(answer_id)
                except Exception:
                    log.exception("Could not stop an answer on the worker")
                raise

    def chat(self, model: str, messages: list[dict[str, Any]], **kwargs: Any) -> str:
        with self.status.call():
            return self.worker.chat.remote(
                model, messages, kwargs.get("options"), kwargs.get("format")
            )

    def embed(
        self, model: str, inputs: list[str], options: dict[str, Any] | None = None
    ) -> list[list[float]]:
        with self.status.call():
            return self.worker.embed.remote(model, inputs, options)


class RemoteReranker:
    def __init__(self, worker: Any, status: WorkerStatus) -> None:
        self.worker, self.status = worker, status

    def score(self, query: str, texts: list[str]) -> list[float]:
        with self.status.call():
            return self.worker.rerank.remote(query, texts)


class RemoteTranscriber:
    def __init__(self, worker: Any, status: WorkerStatus) -> None:
        self.worker, self.status = worker, status

    def transcribe(self, path: str) -> dict[str, Any]:
        with self.status.call():
            return self.worker.transcribe.remote(Path(path).read_bytes(), Path(path).name)


def add_worker_routes(app: FastAPI, status: WorkerStatus) -> None:
    """The page starts the worker with these before it asks, and waits without an open request."""

    @app.post("/api/worker/start")
    def start_worker(request: Request) -> dict:
        app.state.accounts.before_worker_start(request)
        try:
            status.start()
        except GpuLimitError as exc:
            return {"state": "limit", "detail": str(exc)}
        return {"state": status.state(), "gpu": status.gpu}

    @app.get("/api/worker/status")
    def worker_status() -> dict:
        state = status.state()
        if state == "asleep" and status.over_limit():
            return {"state": "limit", "waited_s": 0}
        waited = status.clock() - status.started_at if state == "starting" else 0
        return {"state": state, "waited_s": round(waited), "gpu": status.gpu}
