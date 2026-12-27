"""Sign in with Google, tested with tokens signed here: no test talks to Google."""

import datetime as dt
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from google.auth import crypt, jwt
from google.auth.exceptions import TransportError

from app.auth import google, routes
from tests.test_accounts_api import PASSWORD, _signup, accounts_client  # noqa: F401

CLIENT_ID = "test-client.apps.googleusercontent.com"


def _keypair():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test-google")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    return private, cert.public_bytes(serialization.Encoding.PEM).decode()


PRIVATE, CERT = _keypair()
OTHER_PRIVATE, _ = _keypair()


class _FakeResponse:
    status = 200
    headers: dict[str, str] = {}  # noqa: RUF012 - a fixed fake response
    data = json.dumps({"test-kid": CERT}).encode()


@pytest.fixture
def c(accounts_client, monkeypatch):  # noqa: F811
    """Serves our test certificate where google-auth would fetch Google's."""
    monkeypatch.setattr(google, "_certs_request", lambda *a, **k: _FakeResponse())
    accounts_client.state.settings.accounts.google_client_id = CLIENT_ID
    routes._failed_logins.clear()
    yield accounts_client
    routes._failed_logins.clear()


def _token(private=PRIVATE, **claims) -> str:
    now = int(time.time())
    payload = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "sub": "google-sub-1",
        "email": "asha@example.com",
        "email_verified": True,
        "iat": now,
        "exp": now + 600,
    } | claims
    return jwt.encode(crypt.RSASigner.from_string(private, key_id="test-kid"), payload).decode()


def _google(c, token: str, **extra):
    return c.post("/api/auth/google", json={"credential": token} | extra)


def _bearer(response) -> dict[str, str]:
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _users(c) -> list[dict]:
    return [dict(r) for r in c.app.state.accounts.store._run("SELECT * FROM users")]


def _delete(c, headers, **body):
    return c.request("DELETE", "/api/auth/account", headers=headers, json=body)


# Signing in


def test_a_valid_token_creates_an_account_and_a_session(c):
    response = _google(c, _token())
    headers = _bearer(response)
    assert response.json()["email"] == "asha@example.com"
    assert response.json()["has_password"] is False
    assert c.get("/api/auth/me", headers=headers).json() == {
        "email": "asha@example.com",
        "has_password": False,
    }
    assert c.post("/api/auth/refresh").json()["has_password"] is False
    (user,) = _users(c)
    assert (user["google_sub"], user["password_hash"]) == ("google-sub-1", "")
    assert set(user) == {
        "id",
        "email",
        "password_hash",
        "token_version",
        "created_at",
        "google_sub",
    }


@pytest.mark.parametrize(
    ("claims", "private"),
    [
        ({"aud": "someone-else.apps.googleusercontent.com"}, PRIVATE),
        ({"iss": "https://evil.example.com"}, PRIVATE),
        ({"exp": int(time.time()) - 3600, "iat": int(time.time()) - 7200}, PRIVATE),
        ({"sub": ""}, PRIVATE),
        ({}, OTHER_PRIVATE),  # signed by a key Google does not publish
    ],
    ids=["wrong-aud", "wrong-iss", "expired", "no-sub", "bad-signature"],
)
def test_tokens_that_fail_verification_are_refused(c, claims, private):
    assert _google(c, _token(private, **claims)).status_code == 401
    assert _users(c) == []


def test_text_that_is_no_token_is_refused(c):
    assert _google(c, "not-a-token-at-all-but-long").status_code == 401
    assert _google(c, "\u00e9" * 30).status_code == 401


def test_a_clock_a_few_seconds_apart_is_accepted(c):
    now = int(time.time())
    assert _google(c, _token(iat=now + 6, exp=now + 600)).status_code == 200
    assert _google(c, _token(iat=now + 60, exp=now + 600)).status_code == 401


def test_an_unverified_google_email_is_refused(c):
    assert _google(c, _token(email_verified=False)).status_code == 403
    assert _google(c, _token(email_verified="true")).status_code == 403
    assert _users(c) == []


def test_the_account_is_found_by_sub_even_if_the_email_changed(c):
    _bearer(_google(c, _token()))
    again = _google(c, _token(email="asha.new@example.com"))
    assert again.json()["email"] == "asha@example.com"
    assert len(_users(c)) == 1


def test_a_password_account_is_linked_only_with_its_password(c):
    _signup(c, "asha@example.com")
    asked = _google(c, _token())
    assert asked.status_code == 409 and asked.json()["detail"]["code"] == "link_required"
    assert _google(c, _token(), link_password="not-the-password").status_code == 401
    assert _users(c)[0]["google_sub"] is None
    linked = _google(c, _token(), link_password=PASSWORD)
    assert linked.status_code == 200 and linked.json()["has_password"] is True
    assert _google(c, _token()).status_code == 200  # no password needed any more
    assert len(_users(c)) == 1
    body = {"email": "asha@example.com", "password": PASSWORD}
    assert c.post("/api/auth/login", json=body).status_code == 200


def test_the_mailbox_owner_can_remove_a_password_someone_else_registered(c):
    """Signing up proves nothing about the email, so a stranger must not keep its owner out."""
    stranger = {"email": "asha@gmail.com", "password": PASSWORD}
    their_session = _signup(c, "asha@gmail.com")
    their_cookie = c.cookies["privaterag_refresh"]
    for _ in range(10):  # nor by blocking the email's password
        routes._failed("ignored", "ignored", "asha@gmail.com")

    asked = _google(c, _token(email="asha@gmail.com"))
    assert asked.status_code == 409 and asked.json()["detail"]["can_replace"] is True
    assert _users(c)[0]["password_hash"] and _users(c)[0]["google_sub"] is None  # only asked
    taken = _google(c, _token(email="asha@gmail.com"), replace_password=True)
    assert taken.json()["has_password"] is False
    assert c.get("/api/auth/me", headers=_bearer(taken)).status_code == 200
    assert c.post("/api/auth/refresh").status_code == 200
    assert len(_users(c)) == 1

    assert c.get("/api/auth/me", headers=their_session).status_code == 401
    c.cookies.clear()
    late = c.post("/api/auth/refresh", headers={"Cookie": f"privaterag_refresh={their_cookie}"})
    assert late.status_code == 401
    routes._failed_logins.clear()
    assert c.post("/api/auth/login", json=stranger).status_code == 401


def test_a_workspace_mailbox_counts_as_googles_too(c):
    _signup(c, "asha@example.com")
    answer = _google(c, _token(hd="example.com"), replace_password=True)
    assert answer.status_code == 200 and answer.json()["has_password"] is False


def test_a_mailbox_google_does_not_run_still_needs_the_password(c):
    _signup(c, "asha@example.com")
    answer = _google(c, _token(), replace_password=True)
    assert answer.status_code == 409 and answer.json()["detail"]["can_replace"] is False
    assert _users(c)[0]["google_sub"] is None


def test_another_google_account_cannot_take_over_a_linked_email(c):
    _signup(c, "asha@example.com")
    assert _google(c, _token(), link_password=PASSWORD).status_code == 200
    other = _google(c, _token(sub="google-sub-2"), link_password=PASSWORD)
    assert other.status_code == 409 and other.json()["detail"]["code"] == "email_taken"
    # Not even by removing the password, if Google later gives the address to someone else.
    other = _google(c, _token(sub="google-sub-2", hd="example.com"), replace_password=True)
    assert other.status_code == 409 and other.json()["detail"]["code"] == "email_taken"
    assert [u["google_sub"] for u in _users(c)] == ["google-sub-1"]


def test_first_sign_ins_at_the_same_moment_make_one_account_and_use_one_sign_up(c, monkeypatch):
    c.state.settings.accounts.signups_per_address_per_day = 1
    store = c.app.state.accounts.store
    create = store.create_user

    def slow_create(*args):
        time.sleep(0.1)  # the others arrive while the first one is still being made
        return create(*args)

    monkeypatch.setattr(store, "create_user", slow_create)
    with ThreadPoolExecutor(5) as pool:
        codes = list(pool.map(lambda _: _google(c, _token()).status_code, range(5)))
    assert codes == [200] * 5
    assert len(_users(c)) == 1
    assert store._run("SELECT signups FROM usage")[0][0] == 1


def test_a_password_sign_up_in_the_same_moment_keeps_its_account_and_costs_no_sign_up(
    c, monkeypatch
):
    store = c.app.state.accounts.store
    create = store.create_user

    def beaten_by_a_password_sign_up(email, password_hash, google_sub=None):
        create(email, "their-hash")
        return create(email, password_hash, google_sub)

    monkeypatch.setattr(store, "create_user", beaten_by_a_password_sign_up)
    answer = _google(c, _token())
    assert (answer.status_code, answer.json()["detail"]["code"]) == (409, "link_required")
    assert [(u["password_hash"], u["google_sub"]) for u in _users(c)] == [("their-hash", None)]
    assert store._run("SELECT signups FROM usage")[0][0] == 0


def test_a_linked_account_keeps_its_first_google_id(c):
    store = c.app.state.accounts.store
    user = store.create_user("asha@example.com", "hash", "google-sub-1")
    assert store.link_google(user["id"], "google-sub-2") is False
    assert _users(c)[0]["google_sub"] == "google-sub-1"


def test_an_account_made_by_another_container_is_found(c):
    _bearer(_google(c, _token()))
    accounts = c.app.state.accounts
    (user,) = _users(c)
    accounts.store.delete(user["id"])
    accounts.hosting["catch_up"] = lambda: accounts.store._run(
        "INSERT OR IGNORE INTO users (id, email, password_hash, created_at, google_sub)"
        " VALUES (?, ?, '', ?, ?)",
        (user["id"], user["email"], user["created_at"], user["google_sub"]),
    )
    assert _google(c, _token()).status_code == 200
    assert [u["id"] for u in _users(c)] == [user["id"]]


def test_password_login_on_a_google_only_account_fails_like_a_wrong_password(c):
    _google(c, _token())
    body = {"email": "asha@example.com", "password": "any-password"}
    response = c.post("/api/auth/login", json=body)
    assert response.status_code == 401 and response.json()["detail"] == "Wrong email or password"


# Limits


def test_a_new_account_counts_as_a_sign_up_and_a_known_one_does_not(c):
    c.state.settings.accounts.signups_per_address_per_day = 1
    assert _google(c, _token()).status_code == 200
    assert _google(c, _token()).status_code == 200
    refused = _google(c, _token(sub="google-sub-2", email="bob@example.com"))
    assert refused.status_code == 429
    body = {"email": "cat@example.com", "password": PASSWORD}
    assert c.post("/api/auth/signup", json=body).status_code == 429  # one shared limit


def test_failed_tokens_and_link_passwords_block_the_address_like_failed_logins(c):
    _signup(c, "asha@example.com")
    for _ in range(5):
        assert _google(c, _token(OTHER_PRIVATE)).status_code == 401
        assert _google(c, _token(), link_password="wrong password").status_code == 401
    assert _google(c, _token(), link_password=PASSWORD).status_code == 429
    body = {"email": "asha@example.com", "password": PASSWORD}
    assert c.post("/api/auth/login", json=body).status_code == 429


def test_google_being_unreachable_is_not_the_visitors_failure(c, monkeypatch):
    def down(*args, **kwargs):
        raise TransportError("no network")

    monkeypatch.setattr(google, "_certs_request", down)
    response = _google(c, _token())
    assert response.status_code == 503 and "password" in response.json()["detail"]
    assert not any(routes._failed_logins.values())


def test_the_endpoint_needs_the_apps_own_header(c):
    del c.headers["X-PrivateRAG"]
    assert _google(c, _token()).status_code == 403


# Deleting an account


def test_a_google_only_account_is_deleted_with_a_fresh_token_of_the_same_account(c):
    headers = _bearer(_google(c, _token()))
    now = int(time.time())
    refused = [
        {},
        {"password": ""},
        {"credential": _token(sub="google-sub-2")},
        {"credential": _token(OTHER_PRIVATE)},
        {"credential": _token(iat=now - 400, exp=now + 3200)},  # valid, but not fresh
    ]
    for body in refused:
        assert _delete(c, headers, **body).status_code == 403, body
    assert c.get("/api/auth/me", headers=headers).status_code == 200
    assert _delete(c, headers, credential=_token()).status_code == 204
    assert _users(c) == []
    assert c.get("/api/auth/me", headers=headers).status_code == 401


def test_a_google_token_does_not_delete_an_account_that_is_not_linked(c):
    headers = _signup(c, "asha@example.com")
    assert _delete(c, headers, credential=_token()).status_code == 403
    assert _delete(c, headers, password=PASSWORD).status_code == 204


def test_guessing_the_password_through_account_deletion_is_limited(c):
    headers = _signup(c, "asha@example.com")
    for _ in range(10):
        assert _delete(c, headers, password="wrong password").status_code == 403
    assert _delete(c, headers, password=PASSWORD).status_code == 429


# Configuration


def test_the_web_app_reads_the_client_id_from_the_api(c):
    assert c.get("/api/auth/config").json() == {"google_client_id": CLIENT_ID}
    c.state.settings.accounts.google_client_id = ""
    assert c.get("/api/auth/config").json() == {"google_client_id": ""}
    assert _google(c, _token()).status_code == 404


def test_the_local_app_has_no_google_sign_in(client):
    assert client.get("/api/auth/config").status_code == 404
    assert client.post("/api/auth/google", json={"credential": "x" * 40}).status_code == 404


def test_nothing_about_the_google_account_is_logged(c, caplog):
    caplog.set_level(logging.DEBUG)
    token = _token()
    _google(c, token)
    _google(c, _token(OTHER_PRIVATE))
    assert "google-sub-1" not in caplog.text and token[:40] not in caplog.text
