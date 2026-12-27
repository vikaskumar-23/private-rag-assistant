"""Stop and a closed connection end the model's work: tested with a real server."""

import threading
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager

import httpx
import pytest
import uvicorn

from app import repo
from app.main import create_app
from hosted.saving import save_after_writes
from tests.test_accounts_api import PASSWORD, accounts_client  # noqa: F401

WORDS = 200


@contextmanager
def served(app) -> Iterator[httpx.Client]:
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    _wait_for(lambda: server.started)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", headers={"X-PrivateRAG": "1"}
        ) as http:
            yield http
    finally:
        server.should_exit = True
        thread.join(10)


def _wait_for(ready) -> None:
    deadline = time.time() + 10
    while not ready():
        assert time.time() < deadline
        time.sleep(0.02)


@pytest.fixture
def slow_model(fake_ollama) -> list[str]:
    """What the model wrote; it needs 4 s for the whole answer."""
    fake_ollama.reply = "word " * WORDS
    fast, written = fake_ollama.chat_stream, []

    def slow(*args, **kwargs):
        for part in fast(*args, **kwargs):
            time.sleep(0.02)
            written.append(part.content)
            yield part

    fake_ollama.chat_stream = slow
    return written


def _leave_after_a_few_words(http: httpx.Client, **headers: str) -> str:
    chat = http.post("/api/sessions", json={}, headers=headers).json()["id"]
    form = {"session_id": chat, "content": "hi"}
    with http.stream("POST", "/api/chat", data=form, headers=headers) as response:
        lines = (line for line in response.iter_lines() if line == "event: token")
        for _ in range(5):
            next(lines)
    return chat


def test_leaving_stops_the_model_and_keeps_the_answer_so_far(client, slow_model) -> None:
    with served(create_app(client.state)) as http:
        chat = _leave_after_a_few_words(http)
        _wait_for(lambda: len(http.get(f"/api/sessions/{chat}/messages").json()) == 2)
        time.sleep(0.2)
        assert len(slow_model) < WORDS / 2


def test_stop_ends_the_answer_while_the_connection_stays_open(client, slow_model) -> None:
    """As through the hosted site: its proxy keeps reading after the visitor has left."""
    with served(create_app(client.state)) as http:
        chat = http.post("/api/sessions", json={}).json()["id"]
        assert http.post(f"/api/sessions/{chat}/stop").status_code == 204  # nothing to stop
        assert http.post("/api/sessions/unknown/stop").status_code == 404
        form = {"session_id": chat, "content": "hi"}
        with http.stream("POST", "/api/chat", data=form) as response:
            lines = response.iter_lines()
            for _ in range(5):
                next(line for line in lines if line == "event: token")
            assert http.post(f"/api/sessions/{chat}/stop").status_code == 204
            stored = http.get(f"/api/sessions/{chat}/messages").json()
            assert "event: done" not in list(lines)
        assert [m["role"] for m in stored] == ["user", "assistant"]
        assert stored[1]["content"].startswith("word word")
        assert len(slow_model) < WORDS / 2
        assert client.state.answering == {}


def test_the_hosted_copy_saves_after_the_stopped_answer_is_stored(
    accounts_client,  # noqa: F811
    slow_model,
) -> None:
    app = create_app(accounts_client.state)
    stored: list[tuple[str, int]] = []

    def saved(user: str, chroma: bool) -> None:
        messages = 0
        if user != "_accounts":
            with closing(app.state.accounts.users.get(user).connect()) as conn:
                messages = sum(
                    len(repo.list_messages(conn, s["id"])) for s in repo.list_sessions(conn)
                )
        stored.append((user, messages))

    save_after_writes(app, saved)
    with served(app) as http:
        body = {"email": "ann@example.com", "password": PASSWORD}
        token = http.post("/api/auth/signup", json=body).json()["access_token"]
        assert stored == [("_accounts", 0)]  # a new account is saved before the reply
        _leave_after_a_few_words(http, Authorization=f"Bearer {token}")
        _wait_for(lambda: len(stored) == 4)  # then the new chat, the answer, the question count
    user = stored[1][0]
    assert stored[1:] == [(user, 0), (user, 2), ("_accounts", 0)]
    assert len(slow_model) < WORDS / 2
