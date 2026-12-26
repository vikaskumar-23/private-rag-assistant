"""Keeping visitors of the hosted copy apart, and keeping its cost bounded.

The local app is single-user and does not use this. The hosted copy gives every visitor their own
data folder (and so their own SQLite, ChromaDB and uploads) by swapping the app's `get_state`
dependency; the heavy models are shared and called one at a time.
"""

import shutil
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import HTTPException


def parse_visitor_id(header: str | None) -> str:
    """Only a real UUID, in canonical form, is ever used to build a path."""
    try:
        return str(uuid.UUID(header or ""))
    except ValueError:
        raise HTTPException(400, "Missing or invalid visitor id") from None


class VisitorStates:
    """One app state per visitor, in its own folder; the longest idle ones are removed when there
    are too many."""

    def __init__(
        self,
        root: Path,
        factory: Callable[[Path], Any],
        sample: Path | None = None,
        max_live: int = 20,
        clock: Callable[[], float] = time.monotonic,
        delete_on_evict: bool = True,
    ) -> None:
        self.root, self.factory, self.sample = root, factory, sample
        self.max_live, self.clock = max_live, clock
        self.delete_on_evict = delete_on_evict  # False for accounts: their data is kept
        self._states: dict[str, tuple[Any, float]] = {}
        self._lock = threading.Lock()
        root.mkdir(parents=True, exist_ok=True)

    def get(self, visitor: str) -> tuple[Any, bool]:
        """The visitor's state, and whether it was just created (so earlier data is gone)."""
        with self._lock:
            if visitor in self._states:
                state = self._states[visitor][0]
                self._states[visitor] = (state, self.clock())
                return state, False
            while len(self._states) >= self.max_live:
                oldest = min(self._states, key=lambda v: self._states[v][1])
                self._remove(oldest)
            folder = self.root / visitor
            if self.sample is not None and not folder.exists():
                shutil.copytree(self.sample, folder)
            state = self.factory(folder)
            self._states[visitor] = (state, self.clock())
            return state, True

    def live(self) -> int:
        return len(self._states)

    def drop(self, visitor: str) -> None:
        """Close and delete one visitor's data now (account deletion)."""
        with self._lock:
            if visitor in self._states:
                state, _ = self._states.pop(visitor)
                state.close()
            shutil.rmtree(self.root / visitor, ignore_errors=True)

    def _remove(self, visitor: str) -> None:
        state, _ = self._states.pop(visitor)
        state.close()  # release SQLite and ChromaDB files before deleting them
        if self.delete_on_evict:
            shutil.rmtree(self.root / visitor, ignore_errors=True)


class ModelLock:
    """Wraps the Ollama client so model calls (chat, stream, embed) run one at a time.

    Everything else, such as page views, progress polling and health checks, never waits."""

    _MODEL_CALLS = frozenset({"chat", "chat_stream", "embed"})

    def __init__(self, client: Any) -> None:
        self._client = client
        self._lock = threading.Lock()

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._client, name)
        if name not in self._MODEL_CALLS:
            return attr
        if name == "chat_stream":

            def stream(*args: Any, **kwargs: Any):
                with self._lock:
                    yield from attr(*args, **kwargs)

            return stream

        def call(*args: Any, **kwargs: Any):
            with self._lock:
                return attr(*args, **kwargs)

        return call
