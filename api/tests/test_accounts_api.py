"""Accounts mode (the hosted copy): signup, login, isolation between accounts, limits."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from tests.pdfs import make_pdf

PASSWORD = "correct horse battery"


@pytest.fixture
def accounts_client(settings, fake_ollama, monkeypatch, tmp_path):
    from app.main import create_app
    from app.state import AppState
    from tests.fakes import FakeReranker, FakeTranscriber

    monkeypatch.setenv("PRAG_TOKEN_SECRET", "test-token-secret-" + "x" * 32)
    monkeypatch.setenv("PRAG_ADDRESS_SECRET", "test-address-secret")
    settings.accounts.enabled = True
    settings.accounts.questions_per_day = 2
    state = AppState.create(
        settings, ollama=fake_ollama, reranker=FakeReranker(), transcriber=FakeTranscriber()
    )
    with TestClient(create_app(state), headers={"X-PrivateRAG": "1"}) as client:
        client.state = state  # type: ignore[attr-defined]
        yield client


def _signup(client: TestClient, email: str) -> dict[str, str]:
    response = client.post("/api/auth/signup", json={"email": email, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _upload(client: TestClient, headers, tmp_path, name="policy.pdf"):
    pdf = make_pdf(tmp_path / name, ["The notice period is 30 days."])
    with pdf.open("rb") as fh:
        return client.post(
            "/api/documents", headers=headers, files=[("files", (name, fh, "application/pdf"))]
        )


def test_signup_sets_a_refresh_cookie_and_login_checks_the_password(accounts_client):
    c = accounts_client
    response = c.post("/api/auth/signup", json={"email": "Ann@Example.com", "password": PASSWORD})
    assert response.status_code == 201
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "privaterag_refresh" in cookie
    again = c.post("/api/auth/signup", json={"email": "ann@example.com", "password": PASSWORD})
    assert again.status_code == 409
    short = c.post("/api/auth/signup", json={"email": "bo@example.com", "password": "short"})
    assert short.status_code == 422
    wrong = c.post("/api/auth/login", json={"email": "ann@example.com", "password": "nope nope"})
    unknown = c.post("/api/auth/login", json={"email": "zed@example.com", "password": PASSWORD})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()  # no hint whether the email exists
    ok = c.post("/api/auth/login", json={"email": "ann@example.com", "password": PASSWORD})
    token = ok.json()["access_token"]
    me = c.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["email"] == "ann@example.com"


def test_refresh_uses_the_cookie_and_logout_ends_it(accounts_client):
    c = accounts_client
    _signup(c, "ann@example.com")
    refreshed = c.post("/api/auth/refresh")
    assert refreshed.status_code == 200 and refreshed.json()["access_token"]
    c.post("/api/auth/logout")
    assert c.post("/api/auth/refresh").status_code == 401


def test_accounts_cannot_see_or_touch_each_others_documents(accounts_client, tmp_path):
    c = accounts_client
    ann = _signup(c, "ann@example.com")
    c.cookies.clear()
    bob = _signup(c, "bob@example.com")
    (doc,) = _upload(c, ann, tmp_path).json()

    assert [d["id"] for d in c.get("/api/documents", headers=ann).json()] == [doc["id"]]
    assert c.get("/api/documents", headers=bob).json() == []
    assert c.get(f"/api/documents/{doc['id']}/pages/1", headers=bob).status_code == 404
    assert c.delete(f"/api/documents/{doc['id']}", headers=bob).status_code == 404
    assert c.get(f"/api/documents/{doc['id']}/file", headers=bob).status_code == 404
    assert len(c.get("/api/documents", headers=ann).json()) == 1


def test_signed_out_visitors_cannot_upload(accounts_client, tmp_path):
    c = accounts_client
    response = _upload(c, {"X-Visitor": str(uuid.uuid4())}, tmp_path)
    assert response.status_code == 401
    assert "Sign in" in response.json()["detail"]


def test_questions_per_account_per_day_are_limited(accounts_client):
    c = accounts_client
    ann = _signup(c, "ann@example.com")
    session = c.post("/api/sessions", headers=ann, json={}).json()["id"]
    ask = {"session_id": session, "content": "hi"}
    for _ in range(2):
        assert c.post("/api/chat", headers=ann, data=ask).status_code == 200
    blocked = c.post("/api/chat", headers=ann, data=ask)
    assert blocked.status_code == 429


def test_deleting_an_account_removes_its_data_and_tokens(accounts_client, tmp_path):
    c = accounts_client
    ann = _signup(c, "ann@example.com")
    _upload(c, ann, tmp_path)
    folder = c.state.settings.data_dir / "users"
    assert any(folder.iterdir())
    gone = c.request("DELETE", "/api/auth/account", headers=ann, json={"password": PASSWORD})
    assert gone.status_code == 204
    assert c.get("/api/documents", headers=ann).status_code == 401
    assert not any(folder.iterdir())
    assert c.post("/api/auth/refresh").status_code == 401


def test_the_local_app_has_no_accounts(client):
    assert (
        client.post("/api/auth/login", json={"email": "a@b.c", "password": PASSWORD}).status_code
        == 404
    )


def test_limits_count_the_visitor_behind_the_site_proxy(accounts_client):
    c = accounts_client
    accounts = c.state.settings  # noqa: F841 - the app instance holds Accounts
    a = c.app.state.accounts
    from starlette.requests import Request

    def req(headers):
        return Request(
            {
                "type": "http",
                "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
                "client": ("10.0.0.1", 1),
            }
        )

    assert a.address(req({"x-vercel-forwarded-for": "203.0.113.5"})) != a.address(req({}))
    assert a.address(req({"x-forwarded-for": "203.0.113.5, 10.0.0.9"})) == a.address(
        req({"x-vercel-forwarded-for": "203.0.113.5"})
    )


def test_accounts_have_document_and_size_limits(accounts_client, tmp_path):
    c = accounts_client
    c.state.settings.accounts.max_documents = 1
    c.state.settings.accounts.max_file_mb = 1
    ann = _signup(c, "ann@example.com")
    assert _upload(c, ann, tmp_path).status_code == 201
    second = _upload(c, ann, tmp_path, name="other.pdf")
    assert second.status_code == 413 and "documents" in second.json()["detail"]
    c.state.settings.accounts.max_documents = 5
    big = tmp_path / "big.pdf"
    big.write_bytes(b"%PDF-1.7\n" + b"0" * (2 * 2**20))
    with big.open("rb") as fh:
        response = c.post(
            "/api/documents", headers=ann, files=[("files", ("big.pdf", fh, "application/pdf"))]
        )
    assert response.status_code == 413


def test_documents_over_the_page_limit_are_refused_when_processed(accounts_client, tmp_path):
    c = accounts_client
    c.state.settings.accounts.max_pages = 1
    ann = _signup(c, "ann@example.com")
    pdf = make_pdf(tmp_path / "two.pdf", ["page one", "page two"])
    with pdf.open("rb") as fh:
        c.post("/api/documents", headers=ann, files=[("files", ("two.pdf", fh, "application/pdf"))])
    c.post("/api/documents/process", headers=ann)
    (doc,) = c.get("/api/documents", headers=ann).json()
    assert doc["status"] == "failed"


def test_a_token_never_opens_another_account(accounts_client, monkeypatch):
    """The last guard if a lookup ever returns the wrong row."""
    client = accounts_client
    ann, bob = _signup(client, "ann@b.co"), _signup(client, "bob@b.co")
    store = client.app.state.accounts.store
    wrong = store.by_email("bob@b.co")
    monkeypatch.setattr(store, "get", lambda user_id: wrong)
    assert client.get("/api/auth/me", headers=ann).status_code == 401
    assert client.get("/api/auth/me", headers=bob).status_code == 200


def test_a_page_of_an_unprocessed_pdf_is_read_within_the_limits(accounts_client, tmp_path):
    c = accounts_client
    ann = _signup(c, "ann@example.com")
    document = _upload(c, ann, tmp_path).json()[0]
    page = f"/api/documents/{document['id']}/pages"
    assert c.get(f"{page}/1", headers=ann).json()["text"] == "The notice period is 30 days."
    assert c.get(f"{page}/2", headers=ann).status_code == 404
    c.state.settings.accounts.max_pages = 0  # so this PDF is over the limit
    assert c.get(f"{page}/1", headers=ann).status_code == 413


def _files_on_disk(client) -> list:
    return list((client.state.settings.data_dir / "users").rglob("*.pdf"))


def _pdfs(count: int, kb: int) -> list:
    body = b"%PDF-1.7\n" + b"0" * (kb * 1024)
    return [("files", (f"{n}.pdf", body, "application/pdf")) for n in range(count)]


def test_one_request_cannot_pass_the_account_size_cap(accounts_client):
    c = accounts_client
    c.state.settings.accounts.max_account_mb = 1
    ann = _signup(c, "ann@example.com")
    refused = c.post("/api/documents", headers=ann, files=_pdfs(6, 900))
    assert refused.status_code == 413
    assert _files_on_disk(c) == [] and c.get("/api/documents", headers=ann).json() == []
    assert c.post("/api/documents", headers=ann, files=_pdfs(1, 900)).status_code == 201
    assert c.post("/api/documents", headers=ann, files=_pdfs(1, 200)).status_code == 413
    assert len(_files_on_disk(c)) == 1


def test_parallel_uploads_cannot_pass_the_account_size_cap(accounts_client):
    c = accounts_client
    c.state.settings.accounts.max_account_mb = 1
    ann = _signup(c, "ann@example.com")
    with ThreadPoolExecutor(6) as pool:
        uploads = [
            pool.submit(c.post, "/api/documents", headers=ann, files=_pdfs(1, 900))
            for _ in range(6)
        ]
        codes = sorted(u.result().status_code for u in uploads)
    assert codes == [201] + [413] * 5
    assert len(_files_on_disk(c)) == 1
