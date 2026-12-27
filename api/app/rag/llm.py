"""Minimal synchronous client for the local Ollama HTTP API (chat, vision, embeddings)."""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import Settings

_STAT_KEYS = (
    "total_duration",
    "load_duration",
    "prompt_eval_count",
    "prompt_eval_duration",
    "eval_count",
    "eval_duration",
)


def model_options(settings: Settings, max_tokens: int) -> dict[str, Any]:
    """What every call needs. The length limit ends the text of a model that repeats itself, and a
    different num_ctx would make Ollama load the model again."""
    options = {"num_ctx": settings.chat.num_ctx, "num_predict": max_tokens}
    if settings.ollama.num_gpu is not None:
        options["num_gpu"] = settings.ollama.num_gpu
    return options


def chat_options(settings: Settings, max_tokens: int | None = None) -> dict[str, Any]:
    """For answers; the evaluation uses the same (fixed seed, so reruns are comparable)."""
    return {
        "temperature": settings.chat.temperature,
        "seed": settings.chat.seed,
        **model_options(settings, max_tokens or settings.chat.max_tokens),
    }


class OllamaError(RuntimeError):
    """A failure with a message that is safe and useful to show to the user."""


@dataclass(frozen=True)
class StreamPart:
    content: str
    done: bool = False
    stats: dict[str, int] | None = None


@dataclass(frozen=True)
class ModelInfo:
    name: str
    size_bytes: int
    parameter_size: str | None
    quantization: str | None
    vision: bool
    embedding: bool


class OllamaClient:
    def __init__(
        self,
        base_url: str,
        timeout_s: float = 300,
        keep_alive: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url
        self.keep_alive = keep_alive
        self._http = httpx.Client(
            base_url=base_url, timeout=httpx.Timeout(timeout_s, connect=5), transport=transport
        )
        self._capabilities: dict[str, list[str]] = {}

    def is_up(self) -> bool:
        try:
            self._http.get("/api/version").raise_for_status()
        except httpx.HTTPError:
            return False
        return True

    def capabilities(self, model: str) -> list[str]:
        if model not in self._capabilities:
            response = self._request("POST", "/api/show", model, {"model": model})
            self._capabilities[model] = response.json().get("capabilities") or []
        return self._capabilities[model]

    def list_models(self) -> list[ModelInfo]:
        models = []
        for m in self._request("GET", "/api/tags").json().get("models", []):
            caps = self.capabilities(m["name"])
            details = m.get("details") or {}
            models.append(
                ModelInfo(
                    name=m["name"],
                    size_bytes=m.get("size", 0),
                    parameter_size=details.get("parameter_size"),
                    quantization=details.get("quantization_level"),
                    vision="vision" in caps,
                    embedding="embedding" in caps and "completion" not in caps,
                )
            )
        return models

    def chat_stream(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        options: dict[str, Any] | None = None,
    ) -> Iterator[StreamPart]:
        payload = self._chat_payload(model, messages, options, stream=True)
        try:
            with self._http.stream("POST", "/api/chat", json=payload) as response:
                if response.status_code != 200:
                    response.read()
                    self._raise_for(response, model)
                for line in response.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if "error" in data:
                        raise OllamaError(f"Ollama error: {data['error']}")
                    content = (data.get("message") or {}).get("content", "")
                    if data.get("done"):
                        stats = {k: data[k] for k in _STAT_KEYS if k in data}
                        yield StreamPart(content, done=True, stats=stats)
                    else:
                        yield StreamPart(content)
        except httpx.TransportError as exc:
            raise self._unreachable() from exc

    def chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        options: dict[str, Any] | None = None,
        format: dict[str, Any] | None = None,
    ) -> str:
        payload = self._chat_payload(model, messages, options, stream=False)
        if format is not None:
            payload["format"] = format
        return self._request("POST", "/api/chat", model, payload).json()["message"]["content"]

    def embed(
        self, model: str, inputs: list[str], options: dict[str, Any] | None = None
    ) -> list[list[float]]:
        payload: dict[str, Any] = {"model": model, "input": inputs, "truncate": True}
        if options:
            payload["options"] = options
        return self._request("POST", "/api/embed", model, payload).json()["embeddings"]

    def ps(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/ps").json().get("models", [])

    def unload(self, model: str) -> None:
        self._request("POST", "/api/chat", model, {"model": model, "messages": [], "keep_alive": 0})

    def _chat_payload(
        self,
        model: str,
        messages: list[dict[str, Any]],
        options: dict[str, Any] | None,
        stream: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"model": model, "messages": messages, "stream": stream}
        if options:
            payload["options"] = options
        if self.keep_alive:
            payload["keep_alive"] = self.keep_alive
        # Hidden reasoning tokens would delay the first visible token and break the benchmarks.
        if "thinking" in self.capabilities(model):
            payload["think"] = False
        return payload

    def _request(
        self, method: str, path: str, model: str | None = None, payload: Any = None
    ) -> httpx.Response:
        try:
            response = self._http.request(method, path, json=payload)
        except httpx.TransportError as exc:
            raise self._unreachable() from exc
        if response.status_code != 200:
            self._raise_for(response, model)
        return response

    def _unreachable(self) -> OllamaError:
        return OllamaError(f"Ollama is not reachable at {self.base_url}. Is it running?")

    @staticmethod
    def _raise_for(response: httpx.Response, model: str | None) -> None:
        if response.status_code == 404 and model:
            raise OllamaError(f"Model '{model}' is not installed. Run: ollama pull {model}")
        try:
            detail = response.json().get("error", response.text)
        except ValueError:
            detail = response.text
        raise OllamaError(f"Ollama error ({response.status_code}): {detail}")
