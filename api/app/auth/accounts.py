"""Accounts mode: every request is served from the signed-in user's own data folder.

Signed-out visitors get a throwaway copy of the sample documents and cannot upload. The local app
does not use any of this (accounts.enabled is false there).
"""

import os
import re
from collections.abc import Callable
from datetime import timedelta
from functools import partial
from pathlib import Path

from fastapi import HTTPException, Request

from app.auth.store import AccountStore, address_key
from app.auth.tokens import InvalidToken, TokenUser, issue_token, read_token
from app.auth.visitors import ModelLock, VisitorStates, parse_visitor_id
from app.state import AppState

# Requests that add or remove files need an account.
_NEEDS_ACCOUNT = re.compile(r"^/api/(documents(/|$)|transcribe)")


def _secret(name: str) -> str:
    value = os.environ.get(name, "")
    if len(value) < 16:
        raise RuntimeError(f"Set {name} (at least 16 characters) to turn accounts on")
    return value


class Accounts:
    """`hosting` is given by the hosted copy (hosted/modal_app.py) to keep data on a Volume:
    users_root, prepare_user(user_id), saved(user_id, chroma), forget_user(user_id), store_path,
    catch_up() (read accounts that another container saved, during a redeploy)."""

    def __init__(self, template: AppState, hosting: dict | None = None) -> None:
        hosting = hosting or {}
        self.hosting = hosting
        self.settings = template.settings
        cfg = self.settings.accounts
        self.token_secret = _secret("PRAG_TOKEN_SECRET")
        self.address_secret = _secret("PRAG_ADDRESS_SECRET")
        self.store = AccountStore(
            hosting.get("store_path") or self.settings.data_dir / "accounts.sqlite"
        )
        ollama = ModelLock(template.ollama)  # one model call at a time across all users

        def state_in(folder: Path) -> AppState:
            paths = self.settings.paths.model_copy(update={"data_dir": str(folder)})
            return AppState.create(
                self.settings.model_copy(update={"paths": paths}),
                ollama=ollama,
                reranker=template.retriever.reranker,
                transcriber=template.transcriber,
            )

        def user_state(folder: Path) -> AppState:
            if prepare := hosting.get("prepare_user"):
                prepare(folder.name)  # copy this user's saved data from the Volume
            state = state_in(folder)
            if saved := hosting.get("saved"):
                state.on_change = lambda chroma: saved(folder.name, chroma)
            return state

        root = self.settings.data_dir
        self.users = VisitorStates(
            hosting.get("users_root") or root / "users", user_state, delete_on_evict=False
        )
        sample = Path(cfg.sample_dir) if cfg.sample_dir else None
        self.visitors = VisitorStates(root / "visitors", state_in, sample=sample)

    # Tokens ---------------------------------------------------------------------------------

    def access_token(self, user: dict) -> str:
        minutes = self.settings.accounts.access_minutes
        return issue_token(self._who(user), "access", self.token_secret, timedelta(minutes=minutes))

    def refresh_token(self, user: dict) -> str:
        days = self.settings.accounts.refresh_days
        return issue_token(self._who(user), "refresh", self.token_secret, timedelta(days=days))

    def user_from(self, token: str, kind: str) -> dict:
        try:
            claims = read_token(token, kind, self.token_secret)  # type: ignore[arg-type]
        except InvalidToken:
            raise HTTPException(401, "Please sign in again") from None

        def matching() -> dict | None:
            user = self.store.get(claims.id)
            # Never serve an account the token was not issued for.
            if user and user["id"] == claims.id and user["token_version"] == claims.version:
                return user
            return None

        user = self.or_catch_up(matching)
        if user is None:
            raise HTTPException(401, "Please sign in again")
        return user

    def or_catch_up(self, find: Callable[[], dict | None]) -> dict | None:
        """Look again after reading what another container saved, if nothing is found."""
        found = find()
        if found is None and (catch_up := self.hosting.get("catch_up")):
            catch_up()
            found = find()
        return found

    @staticmethod
    def _who(user: dict) -> TokenUser:
        return TokenUser(id=user["id"], version=user["token_version"])

    # Per-request state ----------------------------------------------------------------------

    def signed_in_user(self, request: Request) -> dict | None:
        header = request.headers.get("authorization", "")
        if not header.lower().startswith("bearer "):
            return None
        return self.user_from(header[7:], "access")

    def address(self, request: Request) -> str:
        """The visitor's address: behind the site's proxy every request comes from the proxy.

        shortcut: these headers can be forged by calling the backend directly. The server-wide
        daily caps on questions and sign-ups, and the count of failures per email, still hold."""
        forwarded = request.headers.get("x-vercel-forwarded-for") or request.headers.get(
            "x-forwarded-for", ""
        )
        host = forwarded.split(",")[0].strip() or (request.client.host if request.client else "")
        return address_key(host or "unknown", self.address_secret)

    def state_for(self, request: Request) -> AppState:
        """Replaces the app's get_state: the signed-in user's folder, or a sample copy."""
        user = self.signed_in_user(request)
        who = user["id"] if user else self.address(request)
        request.state.count_question = partial(self._count_question, who, bool(user))
        request.state.give_back_question = partial(self.give_back, "questions", who)
        request.state.user_id = user["id"] if user else None
        if user:
            return self.users.get(user["id"])
        if request.method != "GET" and _NEEDS_ACCOUNT.match(request.url.path):
            raise HTTPException(401, "Sign in to add your own files. The samples work without it.")
        visitor = parse_visitor_id(request.headers.get("x-visitor"))
        return self.visitors.get(visitor)

    def count_signup(self, address: str) -> None:
        cfg = self.settings.accounts
        limits = {"server": cfg.server_signups_per_day, address: cfg.signups_per_address_per_day}
        full = self.store.take("signups", limits)
        if full == "server":
            raise HTTPException(429, "No more new accounts today. Try tomorrow.")
        if full:
            raise HTTPException(429, "Too many new accounts from this network today")

    def give_back(self, column: str, who: str) -> None:
        for name in ("server", who):
            self.store.give_back(column, name)

    def _count_question(self, who: str, signed_in: bool) -> None:
        cfg = self.settings.accounts
        limit = cfg.questions_per_day if signed_in else cfg.signed_out_questions_per_day
        full = self.store.take("questions", {"server": cfg.server_questions_per_day, who: limit})
        if full == "server":
            raise HTTPException(429, "The hosted copy has answered all it can today. Try tomorrow.")
        if full:
            raise HTTPException(429, f"You have asked {limit} questions today. Try tomorrow.")
