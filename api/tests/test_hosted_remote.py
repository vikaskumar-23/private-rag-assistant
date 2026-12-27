from types import SimpleNamespace

import pytest

from app.auth.store import AccountStore
from app.rag.llm import ModelInfo, StreamPart
from hosted.remote import (
    GPU_BOOT_S,
    GPU_TAIL_S,
    GpuLimitError,
    RemoteOllama,
    RemoteReranker,
    RemoteTranscriber,
    WorkerStatus,
)


class Method:
    """Looks like a Modal method: .remote(), .remote_gen() and .spawn()."""

    def __init__(self, fn):
        self.fn = fn
        self.calls = 0

    def remote(self, *a, **k):
        self.calls += 1
        return self.fn(*a, **k)

    def remote_gen(self, *a, **k):
        self.calls += 1
        yield from self.fn(*a, **k)

    def spawn(self, *a, **k):
        self.calls += 1
        result = self.fn(*a, **k)
        return SimpleNamespace(get=lambda timeout=None: result)


def fake_worker():
    return SimpleNamespace(
        chat=Method(lambda model, messages, options=None, format=None: "described"),
        chat_stream=Method(
            lambda model, messages, options=None, answer_id="": iter(
                [("Hi ", False, None), ("", True, {"eval_count": 2})]
            )
        ),
        embed=Method(lambda model, inputs, options=None: [[0.1, 0.2] for _ in inputs]),
        rerank=Method(lambda query, texts: [float(len(t)) for t in texts]),
        transcribe=Method(lambda data, name: {"text": "hello", "language": "en", "duration": 1.0}),
        list_models=Method(
            lambda: [
                {
                    "name": "m",
                    "size_bytes": 1,
                    "parameter_size": "4B",
                    "quantization": "Q4",
                    "vision": True,
                    "embedding": False,
                }
            ]
        ),
        ping=Method(lambda: "ready"),
        stop_chat=Method(lambda answer_id: None),
    )


def test_only_an_answer_that_is_left_early_is_stopped_on_the_worker():
    worker, stopped, asked = fake_worker(), [], []

    def words(model, messages, options=None, answer_id=""):
        asked.append(answer_id)
        yield from [("Hi ", False, None), ("there", False, None)]

    worker.chat_stream, worker.stop_chat = Method(words), Method(stopped.append)
    ollama = RemoteOllama(worker, WorkerStatus(worker))
    list(ollama.chat_stream("m", []))
    assert stopped == []
    left = ollama.chat_stream("m", [])
    next(left)
    left.close()
    assert stopped == [asked[1]] and asked[0] != asked[1]
    assert ollama.status.calls == 0


def test_the_proxy_has_the_ollama_client_methods_the_app_uses(tmp_path):
    worker = fake_worker()
    status = WorkerStatus(worker)
    model = ModelInfo("m", 1, "4B", "Q4", True, False)
    ollama = RemoteOllama(worker, status, [model])
    assert ollama.chat("m", []) == "described"
    assert list(ollama.chat_stream("m", [])) == [
        StreamPart("Hi "),
        StreamPart("", True, {"eval_count": 2}),
    ]
    assert ollama.embed("e", ["a", "b"]) == [[0.1, 0.2], [0.1, 0.2]]
    assert ollama.list_models() == [model]
    assert worker.list_models.calls == 0  # the model picker never wakes the GPU
    assert RemoteReranker(worker, status).score("q", ["ab", "c"]) == [2.0, 1.0]
    audio = tmp_path / "a.webm"
    audio.write_bytes(b"x")
    assert RemoteTranscriber(worker, status).transcribe(str(audio))["text"] == "hello"


def test_status_never_wakes_the_worker_and_start_does_not_wait(monkeypatch):
    worker = fake_worker()
    clock = [100.0]
    status = WorkerStatus(worker, idle_s=120, clock=lambda: clock[0])
    assert status.state() == "asleep" and worker.ping.calls == 0
    assert RemoteOllama(worker, status).is_up() is False  # health checks must not wake the GPU
    status.start()
    assert status.state() == "ready"  # the fake answers at once
    clock[0] += 121
    assert status.state() == "asleep"  # past the worker's idle window it has scaled to zero


def test_starts_past_the_daily_gpu_time_are_refused(tmp_path):
    worker, clock = fake_worker(), [0.0]
    store = AccountStore(tmp_path / "a.sqlite")
    status = WorkerStatus(worker, 120, lambda: clock[0], budget=store, limit_s=300)
    ollama = RemoteOllama(worker, status)
    for t in (0, 200):  # each start books its 120 s idle tail at once, plus 10 s of work
        clock[0] = t
        status.start()
        clock[0] = t + 10
        ollama.embed("e", ["a"])
    clock[0] = 400
    status.start()  # 260 s booked: one more start is allowed and books 120 s
    clock[0] = 410
    with pytest.raises(GpuLimitError):  # 380 booked + 10 s awake is past 300 s
        ollama.embed("e", ["a"])
    clock[0] = 600
    assert status.over_limit()
    with pytest.raises(GpuLimitError):
        status.start()
    assert store.gpu_today() == (390.0, 3)  # the boot ping counts as 10 s of work
    store.close()


def test_time_asleep_does_not_count_as_gpu_time(tmp_path):
    worker, clock = fake_worker(), [0.0]
    store = AccountStore(tmp_path / "a.sqlite")
    status = WorkerStatus(worker, 120, lambda: clock[0], budget=store, limit_s=300)
    RemoteOllama(worker, status).embed("e", ["a"])
    clock[0] = 100
    assert status.spent_s() == 220  # 120 booked for the idle tail, 100 awake
    clock[0] = 1500
    assert status.state() == "asleep" and not status.over_limit()
    store.close()


def test_an_awake_worker_stops_taking_work_at_the_limit(tmp_path):
    worker, clock = fake_worker(), [0.0]
    store = AccountStore(tmp_path / "a.sqlite")
    status = WorkerStatus(worker, 120, lambda: clock[0], budget=store, limit_s=300)
    ollama = RemoteOllama(worker, status)
    for t in range(0, 180, 60):  # one long busy spell: 120 s tail + 120 s of work so far
        clock[0] = t
        ollama.embed("e", ["a"])
    clock[0] = 190
    with pytest.raises(GpuLimitError):
        ollama.embed("e", ["a"])
    store.close()


def test_the_status_remembers_which_gpu_started():
    worker = fake_worker()
    worker.ping = Method(lambda: "NVIDIA L4")
    status = WorkerStatus(worker)
    status.start()
    assert status.state() == "ready" and status.gpu == "NVIDIA L4"


class ModalTimeout(Exception):
    """Like modal.exception.TimeoutError: not a subclass of the built-in TimeoutError."""


ModalTimeout.__name__ = "TimeoutError"


def test_a_boot_still_running_is_reported_as_starting():
    worker = fake_worker()

    def not_yet(timeout=None):
        raise ModalTimeout()

    worker.ping.spawn = lambda: SimpleNamespace(get=not_yet)
    status = WorkerStatus(worker)
    status.start()
    assert status.state() == "starting"
    assert status.state() == "starting"  # the boot is not forgotten after the first check


def test_the_daily_gpu_cap_is_60_minutes_until_31_december_then_25():
    from datetime import date

    from hosted.remote import gpu_seconds_per_day

    assert gpu_seconds_per_day(date(2026, 12, 31)) == 60 * 60
    assert gpu_seconds_per_day(date(2027, 1, 1)) == 25 * 60


def test_the_limit_message_says_when_live_answers_return(tmp_path):
    store = AccountStore(tmp_path / "a.sqlite")
    status = WorkerStatus(fake_worker(), budget=store, limit_s=lambda: 60.0)
    status.start()
    assert status.over_limit()  # the start booked a 120 s idle tail
    with pytest.raises(GpuLimitError, match="5:30 am India time"):
        status.wake()
    store.close()


def test_a_failed_save_does_not_book_the_same_awake_time_again(tmp_path, monkeypatch):
    clock, store = [0.0], AccountStore(tmp_path / "a.sqlite")
    status = WorkerStatus(fake_worker(), 60, lambda: clock[0], budget=store)
    status.start()
    assert status.state() == "ready"
    clock[0] = 40
    status.used()
    clock[0] = 200
    add_gpu = store.add_gpu

    def booked_but_not_saved(seconds, start=False):
        add_gpu(seconds, start)
        raise OSError("the volume is away")

    monkeypatch.setattr(store, "add_gpu", booked_but_not_saved)
    for _ in range(3):
        with pytest.raises(OSError):
            status.start()
        clock[0] += 100
    monkeypatch.undo()
    seconds, starts = store.gpu_today()
    assert seconds - 60 * starts == 40  # the first spell, once
    store.close()


def test_a_cold_model_call_is_one_start_however_long_it_takes(tmp_path):
    worker, clock = fake_worker(), [0.0]
    store = AccountStore(tmp_path / "a.sqlite")
    status = WorkerStatus(worker, 60, lambda: clock[0], budget=store)
    ollama = RemoteOllama(worker, status)

    def cold(query, texts):
        clock[0] = 30
        assert status.state() == "starting"
        ollama.embed("e", ["a"])  # someone else asks while the first call boots the worker
        return [1.0]

    worker.rerank = Method(cold)
    RemoteReranker(worker, status).score("q", ["a"])
    # 60 s of idle tail and 30 s of work, stored now: this process may end before the next start.
    assert store.gpu_today() == (90.0, 1)
    assert status.spent_s() == 90
    store.close()


def test_a_start_books_what_modal_bills_for_it(tmp_path):
    """The numbers of 27 December 2026: a start that nobody used cost 141 s on Modal's bill."""
    clock, worker, store = [1000.0], fake_worker(), AccountStore(tmp_path / "a.sqlite")
    status = WorkerStatus(
        worker, 60, lambda: clock[0], budget=store, boot_s=GPU_BOOT_S, tail_s=GPU_TAIL_S
    )
    status.start()  # and this process may end before anyone asks something
    assert store.gpu_today() == (141.0, 1)
    assert status.spent_s() == 141

    ollama = RemoteOllama(worker, status)
    clock[0] += 20  # a short call while the booked boot time still runs costs nothing more
    ollama.embed("m", ["a"])
    assert status.state() == "ready"
    assert store.gpu_today() == (141.0, 1)
    clock[0] += 58  # 78 s after the start: 30 s more than the boot
    ollama.embed("m", ["a"])
    assert store.gpu_today() == (171.0, 1)


def test_a_cold_stream_that_is_stopped_leaves_the_worker_awake(tmp_path):
    worker, clock = fake_worker(), [0.0]
    store = AccountStore(tmp_path / "a.sqlite")
    status = WorkerStatus(worker, 60, lambda: clock[0], budget=store)
    answer = RemoteOllama(worker, status).chat_stream("m", [])
    next(answer)
    clock[0] = 90
    assert status.state() == "ready"
    answer.close()
    clock[0] = 100
    assert status.state() == "ready"  # it sleeps 60 s after the reader left
    status.wake()
    assert store.gpu_today() == (150.0, 1)  # one start and 90 s of work
    store.close()
