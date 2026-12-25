import time

import pytest

from app.sse import with_heartbeat


def slow(items, pause, log):
    try:
        for item in items:
            time.sleep(pause)
            yield item
    finally:
        log.append("closed")


def test_a_silent_stream_gets_heartbeat_comments():
    log: list[str] = []
    out = list(with_heartbeat(slow(["a", "b"], 0.3, log), every_s=0.1))
    assert [x for x in out if not x.startswith(":")] == ["a", "b"]
    assert ": ping\n\n" in out and log == ["closed"]


def test_closing_early_stops_the_inner_stream():
    log: list[str] = []
    stream = with_heartbeat(slow(["a", "b", "c", "d"], 0.05, log), every_s=1)
    assert next(stream) == "a"
    stream.close()  # the client went away
    for _ in range(40):
        if log:
            break
        time.sleep(0.05)
    assert log == ["closed"]


def test_errors_from_the_inner_stream_are_raised():
    def broken():
        yield "a"
        raise ValueError("boom")

    stream = with_heartbeat(broken(), every_s=1)
    assert next(stream) == "a"
    with pytest.raises(ValueError, match="boom"):
        next(stream)
