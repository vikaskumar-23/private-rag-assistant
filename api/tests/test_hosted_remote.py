from types import SimpleNamespace

from app.rag.llm import ModelInfo, StreamPart
from hosted.remote import RemoteOllama, RemoteReranker, RemoteTranscriber, WorkerStatus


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
            lambda model, messages, options=None: iter(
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
    )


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
    assert RemoteReranker(worker).score("q", ["ab", "c"]) == [2.0, 1.0]
    audio = tmp_path / "a.webm"
    audio.write_bytes(b"x")
    assert RemoteTranscriber(worker).transcribe(str(audio))["text"] == "hello"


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
