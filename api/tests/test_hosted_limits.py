"""The hosted copy's routes that cost GPU time, and what a failed save may not break."""

import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.routers import documents
from hosted.remote import GpuLimitError, WorkerStatus, add_worker_routes
from hosted.saving import log_failures, save_after_writes
from tests.test_accounts_api import PASSWORD, _signup, _upload, accounts_client  # noqa: F401
from tests.test_accounts_limits import _ask, _made_up
from tests.test_hosted_remote import fake_worker


@pytest.fixture
def c(accounts_client):  # noqa: F811
    """The accounts app with a GPU worker that sleeps after 60 s and may be awake 600 s a day."""
    accounts, client = accounts_client.app.state.accounts, accounts_client
    client.clock, client.worker = [1000.0], fake_worker()
    client.status = WorkerStatus(
        client.worker, 60, lambda: client.clock[0], budget=accounts.store, limit_s=600
    )
    accounts.hosting["gpu"] = client.status
    add_worker_routes(client.app, client.status)
    return client


def _start(c, headers, later=100):
    """Ask for the GPU once it sleeps again."""
    c.clock[0] += later
    return c.post("/api/worker/start", headers=headers)


def test_made_up_addresses_cannot_use_up_the_gpu_time_of_a_day(c):
    ann = _signup(c, "ann@example.com")
    answers = [_start(c, _made_up(n)) for n in range(8)]
    assert [a.status_code for a in answers] == [200] * 6 + [429] * 2  # 60% of 600 s, 60 s each
    assert "Sign in" in answers[-1].json()["detail"]
    assert c.worker.ping.calls == 6
    assert _start(c, ann).json()["state"] == "ready"


def test_one_account_cannot_use_up_the_gpu_time_of_a_day(c):
    ann, bob = _signup(c, "ann@example.com"), _signup(c, "bob@example.com")
    assert [_start(c, ann).status_code for _ in range(7)] == [200] * 5 + [429] * 2  # 50%
    assert _start(c, bob).status_code == 200


def test_keeping_the_gpu_awake_counts_like_starting_it(c):
    visitor, answers = _made_up(1), []
    for _ in range(8):
        answers.append(_start(c, visitor, later=50).status_code)
        c.status.used()  # a model call, so it never sleeps
    assert answers == [200] * 5 + [429] * 3  # 60 s for the start, then 50 s each, up to 300 s
    assert c.worker.ping.calls == 1


def test_the_gpu_does_not_start_for_someone_who_can_ask_nothing_more(c):
    ann = _signup(c, "ann@example.com")
    for _ in range(2):
        assert _ask(c, ann).status_code == 200
    refused = _start(c, ann)
    assert refused.status_code == 429 and "2 questions" in refused.json()["detail"]
    assert _start(c, {"Authorization": "Bearer ended"}).status_code == 401
    assert c.worker.ping.calls == 0


def test_a_visitors_question_count_is_saved_after_the_answer(c):
    app, saves = create_app(c.state), []  # middleware can only be added before the start
    store = app.state.accounts.store
    save_after_writes(app, lambda user, _: saves.append((user, store.count("server"))))
    with TestClient(app, headers={"X-PrivateRAG": "1"}) as client:
        assert _ask(client, {"X-Visitor": str(uuid.uuid4())}).status_code == 200
    assert saves == [("_accounts", 1)]


def test_a_failed_save_does_not_turn_a_sign_up_into_an_error(c, caplog):
    def broken(user, chroma):
        raise OSError("the volume is away")

    app = create_app(c.state)
    save_after_writes(app, log_failures(broken))
    with TestClient(app, headers={"X-PrivateRAG": "1"}) as client:
        body = {"email": "ann@example.com", "password": PASSWORD}
        assert client.post("/api/auth/signup", json=body).status_code == 201
    assert "the volume is away" in caplog.text


def test_a_recording_past_the_gpu_limit_gets_the_message(c, monkeypatch):
    def refuse(path):
        raise GpuLimitError("The GPU has been on for its 60 minutes today")

    monkeypatch.setattr(c.state.transcriber, "transcribe", refuse)
    answer = c.post(
        "/api/transcribe",
        headers=_signup(c, "ann@example.com"),
        files={"audio": ("a.webm", b"\x1aE\xdf\xa3 sound", "audio/webm")},
    )
    assert answer.status_code == 503 and "60 minutes today" in answer.json()["detail"]


def test_the_gpu_time_of_indexing_is_saved_after_it(c, tmp_path, monkeypatch):
    order = []
    c.state.hosting = {"saved": lambda user, _: order.append(user)}
    app = create_app(c.state)
    users = app.state.accounts.users
    index = documents.process_documents

    def slow(*args):
        time.sleep(0.3)
        order.append(("indexed", len(users._held)))  # still held, so it cannot be closed
        index(*args)

    monkeypatch.setattr(documents, "process_documents", slow)
    with TestClient(app, headers={"X-PrivateRAG": "1"}) as client:
        ann = _signup(client, "ann@example.com")
        assert _upload(client, ann, tmp_path).status_code < 300
        order.clear()
        client.post("/api/documents/process", headers=ann)
    assert order[0] == ("indexed", 1) and order[-1] == "_accounts" and len(order) == 3
    assert users._held == []
