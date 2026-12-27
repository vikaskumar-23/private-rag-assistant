import json
import queue
import threading
from collections.abc import Iterator
from typing import Any

HEARTBEAT = ": ping\n\n"  # an SSE comment: clients ignore it


def sse(event: str, data: Any) -> str:
    """Format one Server-Sent Event."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def with_heartbeat(
    events: Iterator[str], every_s: float = 10, stop: threading.Event | None = None
) -> Iterator[str]:
    """Pass `events` through, adding a comment whenever none came for `every_s`. On the hosted
    copy a browser stream that stayed silent for half a minute while the GPU booted never
    delivered the answer. Closing this generator, or setting `stop`, ends `events` too."""
    items: queue.Queue[Any] = queue.Queue()
    stop = stop or threading.Event()
    end = object()

    def pump() -> None:
        try:
            for event in events:
                items.put(event)
                if stop.is_set():
                    break
        except BaseException as exc:  # handed to the reader below
            items.put(exc)
        finally:
            close = getattr(events, "close", None)
            if close:
                close()
            items.put(end)

    worker = threading.Thread(target=pump, daemon=True)
    worker.start()
    try:
        while True:
            try:
                item = items.get(timeout=every_s)
            except queue.Empty:
                yield HEARTBEAT
                continue
            if item is end:
                return
            if isinstance(item, BaseException):
                raise item
            yield item
    finally:
        stop.set()
        worker.join(5)  # the answer so far is stored before the hosted copy saves the database
