"""Signup, login, refresh, logout and account deletion (only when accounts are on)."""

import time
from collections import defaultdict

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth.accounts import Accounts
from app.auth.passwords import hash_password, verify_password

router = APIRouter(prefix="/api/auth")
COOKIE = "privaterag_refresh"
_failed_logins: dict[str, list[float]] = defaultdict(list)


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)


class Password(BaseModel):
    password: str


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
    return {"access_token": accounts.access_token(user), "email": user["email"]}


@router.post("/signup", status_code=201)
def signup(body: Credentials, request: Request, response: Response) -> dict:
    accounts = _accounts(request)
    address = accounts.address(request)
    limit = accounts.settings.accounts.signups_per_address_per_day
    if accounts.store.take("signups", {address: limit}):
        raise HTTPException(429, "Too many new accounts from this network today")
    user = accounts.store.create_user(body.email, hash_password(body.password))
    if user is None:
        accounts.store.give_back("signups", address)
        raise HTTPException(409, "An account with this email already exists")
    return _signed_in(response, request, accounts, user)


@router.post("/login")
def login(body: Credentials, request: Request, response: Response) -> dict:
    accounts = _accounts(request)
    address = accounts.address(request)
    recent = [t for t in _failed_logins[address] if time.time() - t < 900]
    if len(recent) >= 10:
        raise HTTPException(429, "Too many attempts. Wait 15 minutes.")
    user = accounts.or_catch_up(lambda: accounts.store.by_email(body.email))
    if not verify_password(user["password_hash"] if user else None, body.password) or not user:
        _failed_logins[address] = [*recent, time.time()]
        raise HTTPException(401, "Wrong email or password")
    return _signed_in(response, request, accounts, user)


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
    return {"email": user["email"]}


@router.delete("/account", status_code=204)
def delete_account(body: Password, request: Request, response: Response) -> Response:
    """Deletes the account, every document, chat and file in it. Asks for the password again."""
    accounts = _accounts(request)
    user = accounts.signed_in_user(request)
    if user is None:
        raise HTTPException(401, "Not signed in")
    if not verify_password(user["password_hash"], body.password):
        raise HTTPException(403, "Wrong password")
    accounts.users.drop(user["id"])
    accounts.store.delete(user["id"])
    if forget := accounts.hosting.get("forget_user"):
        forget(user["id"])  # and its saved copies on the Volume
    response.delete_cookie(COOKIE, path="/api/auth")
    response.status_code = 204
    return response
