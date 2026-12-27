"""Accounts mode: tokens, daily limits, throttles and what a deleted account leaves behind."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import repo
from app.auth import routes
from app.auth.store import AccountStore
from app.rag.llm import StreamPart
from tests.test_accounts_api import PASSWORD, _signup, _upload, accounts_client  # noqa: F401

JSON = {"Content-Type": "application/json"}
PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture(autouse=True)
def no_failed_logins():
    routes._failed_logins.clear()
    yield
    routes._failed_logins.clear()


@pytest.fixture
def c(accounts_client):  # noqa: F811
    return accounts_client


def _login(c, email="ann@example.com", password=PASSWORD):
    return c.post("/api/auth/login", json={"email": email, "password": password})


def _ask(c, headers):
    session = c.post("/api/sessions", headers=headers, json={}).json()["id"]
    return c.post("/api/chat", headers=headers, data={"session_id": session, "content": "hi"})


# Tokens


def test_signing_out_ends_every_token_of_the_account(c):
    ann = _signup(c, "ann@example.com")
    copied = c.cookies[routes.COOKIE]
    with TestClient(c.app, headers={"X-PrivateRAG": "1"}) as other:
        bob = _signup(other, "bob@example.com")
    assert c.post("/api/auth/logout").status_code == 204
    c.cookies.clear()
    kept = {"Cookie": f"{routes.COOKIE}={copied}"}
    assert c.post("/api/auth/refresh", headers=kept).status_code == 401
    assert c.get("/api/auth/me", headers=ann).status_code == 401
    assert c.get("/api/auth/me", headers=bob).status_code == 200
    assert _login(c).status_code == 200


def test_signing_out_without_a_valid_cookie_still_works(c):
    assert c.post("/api/auth/logout").status_code == 204
    bad = {"Cookie": f"{routes.COOKIE}=nonsense"}
    assert c.post("/api/auth/logout", headers=bad).status_code == 204


def test_access_and_refresh_tokens_are_not_interchangeable(c):
    ann = _signup(c, "ann@example.com")
    refresh = c.cookies[routes.COOKIE]
    c.cookies.clear()
    assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {refresh}"}).status_code == 401
    access = ann["Authorization"].removeprefix("Bearer ")
    cookie = {"Cookie": f"{routes.COOKIE}={access}"}
    assert c.post("/api/auth/refresh", headers=cookie).status_code == 401


def test_an_account_made_by_another_container_is_found(c):
    """At a redeploy two containers run; `catch_up` brings in what the other one saved."""
    accounts, calls = c.app.state.accounts, []
    ann = _signup(c, "ann@example.com")
    row = accounts.store._run("SELECT * FROM users")[0]
    accounts.store.delete(row["id"])

    def catch_up():
        calls.append(1)
        accounts.store._run("INSERT OR IGNORE INTO users VALUES (?, ?, ?, ?, ?, ?)", tuple(row))

    assert c.get("/api/auth/me", headers=ann).status_code == 401
    accounts.hosting["catch_up"] = catch_up
    assert c.get("/api/auth/me", headers=ann).status_code == 200
    accounts.store.delete(row["id"])
    assert _login(c).status_code == 200
    assert _login(c).status_code == 200
    assert len(calls) == 2  # never for an account that is known


# Daily limits


def test_signed_out_questions_are_limited_per_address(c):
    c.state.settings.accounts.signed_out_questions_per_day = 1
    assert _ask(c, {"X-Visitor": str(uuid.uuid4())}).status_code == 200
    blocked = _ask(c, {"X-Visitor": str(uuid.uuid4())})  # a new visitor id is no way around it
    assert blocked.status_code == 429 and "1 questions" in blocked.json()["detail"]


def test_a_question_that_fails_is_not_counted(c, fake_ollama):
    c.state.settings.accounts.signed_out_questions_per_day = 1
    c.state.settings.accounts.server_questions_per_day = 1
    visitor = {"X-Visitor": str(uuid.uuid4())}
    for body, status in (({"session_id": "none", "content": "hi"}, 404), ({}, 422)):
        assert c.post("/api/chat", data=body, headers=visitor).status_code == status
    fake_ollama.error = "the model is off"
    assert "the model is off" in _ask(c, visitor).text
    fake_ollama.error = None
    assert _ask(c, visitor).status_code == 200
    assert _ask(c, visitor).status_code == 429


def test_the_server_has_a_daily_limit_of_its_own(c):
    c.state.settings.accounts.server_questions_per_day = 1
    assert _ask(c, _signup(c, "ann@example.com")).status_code == 200
    blocked = _ask(c, _signup(c, "bob@example.com"))
    assert blocked.status_code == 429 and "hosted copy" in blocked.json()["detail"]


def test_sign_ups_are_limited_per_address(c):
    c.state.settings.accounts.signups_per_address_per_day = 2
    _signup(c, "ann@example.com")
    body = {"email": "ann@example.com", "password": PASSWORD}
    assert c.post("/api/auth/signup", json=body).status_code == 409  # does not use up a sign-up
    _signup(c, "bob@example.com")
    body["email"] = "cat@example.com"
    assert c.post("/api/auth/signup", json=body).status_code == 429


def test_sign_ups_have_a_daily_limit_for_the_whole_server(c):
    c.state.settings.accounts.server_signups_per_day = 1
    _signup(c, "ann@example.com")
    other = {"X-Forwarded-For": "203.0.113.7"}
    body = {"email": "ann@example.com", "password": PASSWORD}
    assert c.post("/api/auth/signup", json=body, headers=other).status_code == 429
    c.state.settings.accounts.server_signups_per_day = 2
    assert c.post("/api/auth/signup", json=body, headers=other).status_code == 409
    body["email"] = "bob@example.com"  # the refused sign-up was given back
    assert c.post("/api/auth/signup", json=body, headers=other).status_code == 201


def test_parallel_requests_cannot_pass_the_daily_limits(c):
    c.state.settings.accounts.signups_per_address_per_day = 3

    def signup(n):
        body = {"email": f"user{n}@example.com", "password": PASSWORD}
        return c.post("/api/auth/signup", json=body).status_code

    with ThreadPoolExecutor(12) as pool:
        assert sorted(pool.map(signup, range(12))) == [201] * 3 + [429] * 9
        store = c.app.state.accounts.store
        taken = list(pool.map(lambda _: store.take("questions", {"a": 2, "server": 9}), range(12)))
    assert taken.count(None) == 2 and taken.count("a") == 10
    assert store.count("server") == 2  # refused questions do not use up the server's


def test_ten_wrong_passwords_block_the_address_for_a_while(c):
    _signup(c, "ann@example.com")
    assert [_login(c, password="wrong password").status_code for _ in range(10)] == [401] * 10
    assert _login(c).status_code == 429
    for times in routes._failed_logins.values():
        times[:] = [t - 901 for t in times]
    assert _login(c).status_code == 200


def test_made_up_addresses_do_not_allow_more_password_guesses(c):
    _signup(c, "ann@example.com")

    def guess(n, email="ann@example.com", password="wrong password"):
        body = {"email": email, "password": password}
        address = {"X-Forwarded-For": f"203.0.113.{n}"}
        return c.post("/api/auth/login", json=body, headers=address).status_code

    assert [guess(n) for n in range(10)] == [401] * 10
    assert guess(11, "ANN@example.com", PASSWORD) == 429
    assert guess(12, "bob@example.com") == 401  # other accounts are not blocked


def test_address_keys_are_deleted_after_two_days(tmp_path):
    path = tmp_path / "accounts.sqlite"
    store = AccountStore(path)
    old = "INSERT INTO usage (who, day, signups) VALUES (?, '2020-01-01', 1)"
    for who in ("addr:old", "server"):
        store._run(old, (who,))
    store.take("questions", {"addr:new": 5})
    names = "SELECT who FROM usage ORDER BY who"
    assert [r[0] for r in store._run(names)] == ["addr:new", "server"]
    store._run(old, ("addr:old",))
    store.close()
    store = AccountStore(path)  # also when nobody asks anything
    assert [r[0] for r in store._run(names)] == ["addr:new", "server"]
    store.close()


# Data


def test_deleting_an_account_needs_its_password(c):
    ann = _signup(c, "ann@example.com")
    wrong = c.request("DELETE", "/api/auth/account", headers=ann, json={"password": "not this"})
    assert wrong.status_code == 403
    assert c.get("/api/auth/me", headers=ann).status_code == 200


def test_chat_images_count_towards_the_account_size(c, tmp_path):
    c.state.settings.accounts.max_account_mb = 1
    ann = _signup(c, "ann@example.com")
    session = c.post("/api/sessions", headers=ann, json={}).json()["id"]

    def send():
        image = {"image": ("a.png", PNG + b"0" * 700 * 1024, "image/png")}
        data = {"session_id": session, "content": "What is this?"}
        return c.post("/api/chat", headers=ann, data=data, files=image)

    assert send().status_code == 200
    refused = send()
    assert refused.status_code == 413 and "MB left" in refused.json()["detail"]
    assert len(list((c.state.settings.data_dir / "users").rglob("*.png"))) == 1
    pdf = [("files", ("a.pdf", b"%PDF-1.7\n" + b"0" * 700 * 1024, "application/pdf"))]
    assert c.post("/api/documents", headers=ann, files=pdf).status_code == 413


def test_a_document_deleted_while_it_is_indexed_leaves_nothing(c, tmp_path, monkeypatch):
    ann = _signup(c, "ann@example.com")
    (doc,) = _upload(c, ann, tmp_path).json()
    (user_id,) = [r["id"] for r in c.app.state.accounts.store._run("SELECT id FROM users")]
    state = c.app.state.accounts.users.get(user_id)
    add = state.store.add

    def delete_then_add(*args, **kwargs):  # the delete arrives while the vectors are written
        with state.connect() as conn:
            repo.delete_document(conn, doc["id"])
        return add(*args, **kwargs)

    monkeypatch.setattr(state.store, "add", delete_then_add)
    c.post("/api/documents/process", headers=ann)
    assert c.get("/api/documents", headers=ann).json() == []
    assert state.store.count() == 0


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/api/sessions", rb'{"title": "\ud800"}'),
        ("POST", "/api/sessions", rb'{"title": "' + b"x" * 200 + rb'\ud800"}'),
        ("PUT", "/api/sessions/{session}/scope", rb'{"document_ids": ["\ud800"]}'),
        ("POST", "/api/auth/signup", rb'{"email": "\ud800@b.co", "password": "long enough"}'),
        ("POST", "/api/auth/signup", rb'{"email": "a@b.co", "password": "\ud800 long enough"}'),
        ("POST", "/api/auth/login", rb'{"email": "a@b.co", "password": "\ud800"}'),
        ("DELETE", "/api/auth/account", rb'{"password": "\ud800"}'),
    ],
)
def test_half_a_character_is_a_wrong_input_not_a_crash(c, method, path, body):
    ann = _signup(c, "ann@example.com")
    session = c.post("/api/sessions", headers=ann, json={}).json()["id"]
    url = path.replace("{session}", session)
    assert c.request(method, url, content=body, headers={**ann, **JSON}).status_code == 422


# Callers that make up their address, and visitors as a group


def _made_up(n):
    return {"X-Visitor": str(uuid.uuid4()), "X-Forwarded-For": f"203.0.113.{n}"}


def test_made_up_addresses_cannot_use_up_the_questions_of_accounts(c):
    c.state.settings.accounts.server_questions_per_day = 5
    ann = _signup(c, "ann@example.com")
    answers = [_ask(c, _made_up(n)) for n in range(5)]
    assert [a.status_code for a in answers] == [200] * 3 + [429] * 2  # 60% of 5
    assert "Sign in" in answers[-1].json()["detail"]
    assert _ask(c, ann).status_code == 200


def test_made_up_addresses_cannot_use_up_the_sign_ups_of_a_day(c):
    c.state.settings.accounts.server_signups_per_day = 5

    def signup(client, n):
        body = {"email": f"user{n}@example.com", "password": PASSWORD}
        return client.post("/api/auth/signup", json=body, headers=_made_up(n)).status_code

    assert [signup(c, n) for n in range(5)] == [201] * 4 + [429]  # 80% of 5
    elsewhere = TestClient(c.app, headers={"X-PrivateRAG": "1"}, client=("198.51.100.1", 1))
    assert signup(elsewhere, 6) == 201


def test_a_visitor_is_kept_until_their_answer_has_ended(c, fake_ollama, monkeypatch):
    accounts, asking = c.app.state.accounts, str(uuid.uuid4())
    accounts.visitors.max_live = 1
    held = []

    def stream(*args, **kwargs):
        accounts.visitors.get(str(uuid.uuid4()))  # someone new arrives while the answer is written
        held.extend(accounts.visitors._held)
        yield StreamPart("Hello")
        yield StreamPart("", True, {})

    monkeypatch.setattr(fake_ollama, "chat_stream", stream)
    assert "Hello" in _ask(c, {"X-Visitor": asking}).text
    assert held == [asking]
    assert asking in accounts.visitors._states
    c.get("/api/sessions")  # refused, without a visitor id
    assert accounts.visitors._held == []


def test_old_failed_sign_ins_do_not_pile_up():
    now = routes.time.time()
    routes._failed_logins.update({f"addr:{n}": [now - 1000] for n in range(10_000)})
    routes._failed_logins["addr:recent"] = [now - 10]
    routes._failed(401, "Wrong", "addr:new")
    assert set(routes._failed_logins) == {"addr:recent", "addr:new"}


def test_an_accounts_file_of_an_older_version_gets_the_new_column(tmp_path):
    store = AccountStore(tmp_path / "a.sqlite")
    store.take("questions", {"server": 5})
    store._run("ALTER TABLE usage DROP COLUMN seconds")
    store.close()
    store = AccountStore(tmp_path / "a.sqlite")
    store.add_seconds(["server"], 2.5)
    assert (store.count("server"), store.count("server", "seconds")) == (1, 2.5)
    store.close()
