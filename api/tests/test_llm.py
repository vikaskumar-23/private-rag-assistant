import json

import httpx
import pytest

from app.rag.llm import OllamaClient, OllamaError


def _ndjson(*objs: dict) -> bytes:
    return b"".join(json.dumps(o).encode() + b"\n" for o in objs)


def _client(handler) -> OllamaClient:
    return OllamaClient("http://ollama.test", transport=httpx.MockTransport(handler))


def _show(capabilities: list[str]) -> httpx.Response:
    return httpx.Response(200, json={"capabilities": capabilities, "details": {}})


def test_chat_stream_yields_tokens_then_stats() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return _show(["completion"])
        body = _ndjson(
            {"message": {"content": "Hel"}, "done": False},
            {"message": {"content": "lo"}, "done": False},
            {"message": {"content": ""}, "done": True, "eval_count": 2, "eval_duration": 10},
        )
        return httpx.Response(200, content=body)

    parts = list(_client(handler).chat_stream("m", [{"role": "user", "content": "hi"}]))

    assert [p.content for p in parts] == ["Hel", "lo", ""]
    assert parts[-1].done is True
    assert parts[-1].stats == {"eval_count": 2, "eval_duration": 10}


def test_thinking_models_get_think_false_others_do_not() -> None:
    sent: dict[str, dict] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        if request.url.path == "/api/show":
            caps = ["completion", "thinking"] if payload["model"] == "thinker" else ["completion"]
            return _show(caps)
        sent[payload["model"]] = payload
        return httpx.Response(200, content=_ndjson({"message": {"content": ""}, "done": True}))

    client = _client(handler)
    list(client.chat_stream("thinker", []))
    list(client.chat_stream("plain", []))

    assert sent["thinker"]["think"] is False
    assert "think" not in sent["plain"]


def test_missing_model_raises_readable_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'ghost' not found"})

    with pytest.raises(OllamaError, match="ollama pull ghost"):
        list(_client(handler).chat_stream("ghost", []))


def test_unreachable_server_raises_readable_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    client = _client(handler)
    with pytest.raises(OllamaError, match="not reachable"):
        client.embed("e", ["x"])
    assert client.is_up() is False


def test_error_line_inside_stream_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return _show(["completion"])
        body = _ndjson({"message": {"content": "a"}, "done": False}, {"error": "out of memory"})
        return httpx.Response(200, content=body)

    stream = _client(handler).chat_stream("m", [])
    assert next(stream).content == "a"
    with pytest.raises(OllamaError, match="out of memory"):
        next(stream)


def test_embed_returns_one_vector_per_input() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["input"] == ["a", "b"]
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2], [0.3, 0.4]]})

    assert _client(handler).embed("e", ["a", "b"]) == [[0.1, 0.2], [0.3, 0.4]]


def test_list_models_flags_vision_and_embedding() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "qwen",
                            "size": 3,
                            "details": {"parameter_size": "4B", "quantization_level": "Q4_K_M"},
                        },
                        {"name": "nomic", "size": 1, "details": {}},
                    ]
                },
            )
        model = json.loads(request.content)["model"]
        return _show(["completion", "vision"] if model == "qwen" else ["embedding"])

    models = {m.name: m for m in _client(handler).list_models()}

    assert models["qwen"].vision is True
    assert models["qwen"].embedding is False
    assert models["qwen"].quantization == "Q4_K_M"
    assert models["nomic"].embedding is True
