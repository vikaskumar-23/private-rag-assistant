"""Signup, login, Google sign-in, refresh, logout and account deletion (only with accounts on)."""

import threading
import time
from collections import defaultdict

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth.accounts import Accounts
from app.auth.google import (
    GoogleIdentity,
    GoogleUnavailable,
    InvalidGoogleToken,
    UnverifiedGoogleEmail,
    verify_google_token,
)
from app.auth.passwords import hash_password, verify_password

router = APIRouter(prefix="/api/auth")
COOKIE = "privaterag_refresh"
FRESH_S = 300  # how old a Google token may be when it confirms deleting an account
_failed_logins: dict[str, list[float]] = defaultdict(list)
_new_google_account = threading.Lock()


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)


class GoogleCredential(BaseModel):
    credential: str = Field(min_length=20, max_length=4096)  # the ID token from Google's button
    link_password: str | None = Field(default=None, max_length=200)
    replace_password: bool = False  # "I did not set that password": remove it instead


class Confirmation(BaseModel):
    """The password, or a fresh Google token for an account that signs in with Google."""

    password: str = Field(default="", max_length=200)
    credential: str | None = Field(default=None, max_length=4096)


def _accounts(request: Request) -> Accounts:
    return request.app.state.accounts


def _signed_in(response: Response, request: Request, accounts: Accounts, user: dict) -> dict:
    response.set_cookie(
        COOKIE,
        accounts.refresh_token(user),
        max_age=accounts.settings.accounts.refresh_days * 86400,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
        path="/api/auth",
    )
    return {"access_token": accounts.access_token(user), **_public(user)}


def _public(user: dict) -> dict:
    return {"email": user["email"], "has_password": bool(user["password_hash"])}


def _refuse_after_failures(*names: str) -> None:
    """One limit for every way to guess: passwords, Google tokens, linking and deleting.

    Counted per address and per email: a caller can forge the address, but not the email of the
    account to break into. Anyone can thereby block an email's password for 15 minutes."""
    for name in map(str.lower, names):
        recent = [t for t in _failed_logins.pop(name, []) if time.time() - t < 900]
        if recent:
            _failed_logins[name] = recent
        if len(recent) >= 10:
            raise HTTPException(429, "Too many attempts. Wait 15 minutes.")


def _failed(status: int, detail: str, *names: str) -> HTTPException:
    if len(_failed_logins) > 10_000:  # names that nobody tries again are only dropped here
        for name, times in list(_failed_logins.items()):
            if not times or time.time() - times[-1] > 900:
                _failed_logins.pop(name, None)
    for name in map(str.lower, names):
        _failed_logins[name].append(time.time())
    return HTTPException(status, detail)


def _google_identity(accounts: Accounts, token: str, address: str, status: int) -> GoogleIdentity:
    client_id = accounts.settings.accounts.google_client_id
    if not client_id:
        raise HTTPException(404, "Google sign-in is off")
    try:
        return verify_google_token(token, client_id)
    except GoogleUnavailable:
        raise HTTPException(
            503, "Google cannot be reached right now. Try again, or use your password."
        ) from None
    except UnverifiedGoogleEmail:
        raise HTTPException(403, "Google has not verified this email address") from None
    except InvalidGoogleToken:
        raise _failed(status, "Google sign-in failed. Please try again.", address) from None


@router.post("/signup", status_code=201)
def signup(body: Credentials, request: Request, response: Response) -> dict:
    accounts = _accounts(request)
    counted = accounts.count_signup(request)
    user = accounts.store.create_user(body.email, hash_password(body.password))
    if user is None:
        accounts.give_back("signups", counted)
        raise HTTPException(409, "An account with this email already exists")
    return _signed_in(response, request, accounts, user)


@router.post("/login")
def login(body: Credentials, request: Request, response: Response) -> dict:
    accounts = _accounts(request)
    address = accounts.address(request)
    _refuse_after_failures(address, body.email)
    user = accounts.or_catch_up(lambda: accounts.store.by_email(body.email))
    if not verify_password(user["password_hash"] if user else None, body.password) or not user:
        raise _failed(401, "Wrong email or password", address, body.email)
    return _signed_in(response, request, accounts, user)


@router.get("/config")
def config(request: Request) -> dict:
    """What the sign-in dialog needs to know. The client id is public by design."""
    return {"google_client_id": _accounts(request).settings.accounts.google_client_id}


@router.post("/google")
def google_sign_in(body: GoogleCredential, request: Request, response: Response) -> dict:
    """Signs in with a Google ID token; the first time it creates the account."""
    accounts = _accounts(request)
    address = accounts.address(request)
    _refuse_after_failures(address)
    identity = _google_identity(accounts, body.credential, address, 401)
    user = _google_account(accounts, identity, body, request)
    return _signed_in(response, request, accounts, user)


def _google_account(
    accounts: Accounts, identity: GoogleIdentity, body: GoogleCredential, request: Request
) -> dict:
    """The account of this Google id, never found by the email alone: anyone can register an
    email with a password without owning it, so such an account is linked only with its password.

    If a stranger did that, the email's owner cannot know the password and says so with
    `replace_password`: it is removed, and every session started with it ends."""
    store = accounts.store

    def existing() -> dict | None:
        return store.by_google(identity.sub) or store.by_email(identity.email)

    user = accounts.or_catch_up(existing)
    if user is None:
        # One at a time, and look again: requests of one person at the same moment would each
        # hold a sign-up, and the limit would refuse some of them.
        with _new_google_account:
            user = existing()
            if user is None:
                counted = accounts.count_signup(request)
                if created := store.create_user(identity.email, "", identity.sub):
                    return created
                accounts.give_back("signups", counted)
                user = existing()  # a password sign-up took the email in this moment
    if user and user["google_sub"] == identity.sub:
        return user
    if user is None or user["google_sub"]:
        raise HTTPException(
            409,
            {"code": "email_taken", "message": "This email belongs to another Google account."},
        )
    replace = body.replace_password and identity.owns_mailbox
    if not replace:
        if body.link_password is None:
            message = "An account with this email already exists."
            can_replace = identity.owns_mailbox
            raise HTTPException(
                409, {"code": "link_required", "message": message, "can_replace": can_replace}
            )
        _refuse_after_failures(user["email"])
        if not verify_password(user["password_hash"], body.link_password):
            raise _failed(401, "Wrong password", accounts.address(request), user["email"])
    linked = store.link_google(user["id"], identity.sub, remove_password=replace)
    if not linked or not (user := store.get(user["id"])):
        raise HTTPException(409, "This account was changed in the meantime. Please try again.")
    return user


@router.post("/refresh")
def refresh(request: Request, response: Response) -> dict:
    accounts = _accounts(request)
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Please sign in")
    return _signed_in(response, request, accounts, accounts.user_from(token, "refresh"))


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response) -> Response:
    """Ends every session of the account, so a copied token or cookie stops working too."""
    accounts = _accounts(request)
    try:
        user = accounts.user_from(request.cookies.get(COOKIE, ""), "refresh")
        accounts.store.bump_version(user["id"])
    except HTTPException:
        pass  # no session left to end
    response.delete_cookie(COOKIE, path="/api/auth")
    response.status_code = 204
    return response


@router.get("/me")
def me(request: Request) -> dict:
    user = _accounts(request).signed_in_user(request)
    if user is None:
        raise HTTPException(401, "Not signed in")
    return _public(user)


@router.delete("/account", status_code=204)
def delete_account(body: Confirmation, request: Request, response: Response) -> Response:
    """Deletes the account, every document, chat and file in it. Being signed in is not enough:
    it needs the password again, or a new Google token for the same Google account."""
    accounts = _accounts(request)
    user = accounts.signed_in_user(request)
    if user is None:
        raise HTTPException(401, "Not signed in")
    address = accounts.address(request)
    _refuse_after_failures(address, user["email"])
    if body.credential:  # 403, not 401: the session itself is fine
        identity = _google_identity(accounts, body.credential, address, 403)
        if identity.sub != user["google_sub"] or identity.age_s > FRESH_S:
            raise _failed(403, "Confirm with the Google account you sign in with", address)
    elif not verify_password(user["password_hash"], body.password):
        raise _failed(403, "Wrong password", address, user["email"])
    accounts.users.drop(user["id"])
    accounts.store.delete(user["id"])
    if forget := accounts.hosting.get("forget_user"):
        forget(user["id"])  # and its saved copies on the Volume
    response.delete_cookie(COOKIE, path="/api/auth")
    response.status_code = 204
    return response
