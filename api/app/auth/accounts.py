"""Accounts mode: every request is served from the signed-in user's own data folder.

Signed-out visitors get a throwaway copy of the sample documents and cannot upload. The local app
does not use any of this (accounts.enabled is false there).
"""

import os
import re
import threading
from collections.abc import AsyncIterator, Callable, Iterable
from datetime import timedelta
from functools import partial
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from app.auth.store import AccountStore, address_key, today
from app.auth.tokens import InvalidToken, TokenUser, issue_token, read_token
from app.auth.visitors import ModelLock, VisitorStates, parse_visitor_id
from app.state import AppState

# Requests that add or remove files need an account.
_NEEDS_ACCOUNT = re.compile(r"^/api/(documents(/|$)|transcribe)")
_USES_GPU = re.compile(r"^/api/(chat|transcribe|documents/process)$")
VISITORS = "visitors"  # everyone without an account, counted together


def _secret(name: str) -> str:
    value = os.environ.get(name, "")
    if len(value) < 16:
        raise RuntimeError(f"Set {name} (at least 16 characters) to turn accounts on")
    return value


class Accounts:
    """`hosting` is given by the hosted copy (hosted/modal_app.py) to keep data on a Volume:
    users_root, prepare_user(user_id), saved(user_id, chroma), forget_user(user_id), store_path,
    catch_up() (read accounts that another container saved, during a redeploy), gpu (its
    WorkerStatus)."""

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

                def on_change(chroma: bool) -> None:
                    saved(folder.name, chroma)
                    saved("_accounts", False)  # the GPU time that indexing used

                state.on_change = on_change
            return state

        root = self.settings.data_dir
        self.users = VisitorStates(
            hosting.get("users_root") or root / "users", user_state, delete_on_evict=False
        )
        sample = Path(cfg.sample_dir) if cfg.sample_dir else None
        self.visitors = VisitorStates(root / "visitors", state_in, sample=sample)
        # Who asked the GPU for something last, and how long it was awake today by then.
        self._gpu_names: tuple[str, ...] = ()
        self._gpu_spent, self._gpu_day = 0.0, ""
        self._gpu_lock = threading.Lock()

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

        These headers can be made up by calling the backend directly, so every daily limit that
        uses them stands next to ones that do not: see _shared_limits."""
        forwarded = request.headers.get("x-vercel-forwarded-for") or request.headers.get(
            "x-forwarded-for", ""
        )
        host = forwarded.split(",")[0].strip() or (request.client.host if request.client else "")
        return address_key(host or "unknown", self.address_secret)

    def _shared_limits(self, request: Request, most: float, visitor: bool) -> dict[str, float]:
        """What the caller may use of a daily `most` together with others, whatever address it
        claims. All visitors without an account share one part, so the rest is left for accounts.

        shortcut: the connecting address is the site's proxy for everyone who uses the site, so its
        limit is high. A secret header set by the proxy would allow exact ones."""
        cfg = self.settings.accounts
        host = request.client.host if request.client else "unknown"
        connection = address_key(f"connection {host}", self.address_secret)
        limits = {connection: most * cfg.connection_share}
        if visitor:
            limits[VISITORS] = most * cfg.visitors_share
        return limits

    async def state_for(self, request: Request) -> AsyncIterator[AppState]:
        """Replaces the app's get_state: the signed-in user's folder, or a sample copy, kept until
        the reply and its background work have ended.

        Async, so that the release also runs when the request is cancelled."""
        try:
            yield await run_in_threadpool(self._hold_state, request)
        finally:
            if release := getattr(request.state, "release_state", None):
                release()

    def _hold_state(self, request: Request) -> AppState:
        user = self.signed_in_user(request)
        who = user["id"] if user else self.address(request)
        limits = self._question_limits(request, user, who)
        request.state.count_question = partial(self._count_question, limits, who)
        request.state.give_back_question = partial(self.give_back, "questions", limits)
        request.state.user_id = user["id"] if user else None
        if user:
            states, key = self.users, user["id"]
        else:
            if request.method != "GET" and _NEEDS_ACCOUNT.match(request.url.path):
                raise HTTPException(
                    401, "Sign in to add your own files. The samples work without it."
                )
            states, key = self.visitors, parse_visitor_id(request.headers.get("x-visitor"))
        if request.method == "POST" and _USES_GPU.match(request.url.path):
            self._use_gpu(request, user, who)
        state = states.hold(key)
        request.state.release_state = partial(states.release, key)
        return state

    def count_signup(self, request: Request) -> Iterable[str]:
        """Returns the names it was counted for, to give it back."""
        cfg = self.settings.accounts
        most, address = cfg.server_signups_per_day, self.address(request)
        shared = self._shared_limits(request, most, visitor=False)  # only visitors sign up
        limits = {"server": most, **shared, address: cfg.signups_per_address_per_day}
        full = self.store.take("signups", limits)
        if full == "server":
            raise HTTPException(429, "No more new accounts today. Try tomorrow.")
        if full:
            raise HTTPException(429, "Too many new accounts from this network today")
        return limits

    def give_back(self, column: str, names: Iterable[str]) -> None:
        for name in names:
            self.store.give_back(column, name)

    def _question_limits(self, request: Request, user: dict | None, who: str) -> dict[str, float]:
        cfg = self.settings.accounts
        most = cfg.server_questions_per_day
        own = cfg.questions_per_day if user else cfg.signed_out_questions_per_day
        return {"server": most, **self._shared_limits(request, most, visitor=not user), who: own}

    def _refuse_questions(self, full: str | None, limits: dict[str, float], who: str) -> None:
        if full is None:
            return
        if full == "server":
            raise HTTPException(429, "The hosted copy has answered all it can today. Try tomorrow.")
        if full == VISITORS:
            raise HTTPException(
                429, "The questions without an account are used up today. Sign in, or try tomorrow."
            )
        if full == who:
            raise HTTPException(429, f"You have asked {limits[who]} questions today. Try tomorrow.")
        raise HTTPException(429, "Too many questions from this network today. Try tomorrow.")

    def _count_question(self, limits: dict[str, float], who: str) -> None:
        self._refuse_questions(self.store.take("questions", limits), limits, who)

    def before_worker_start(self, request: Request) -> None:
        """Refuses a caller who can ask nothing more today: starting the GPU costs its time too."""
        user = self.signed_in_user(request)
        who = user["id"] if user else self.address(request)
        limits = self._question_limits(request, user, who)
        self._refuse_questions(self.store.full("questions", limits), limits, who)
        self._use_gpu(request, user, who)

    def _use_gpu(self, request: Request, user: dict | None, who: str) -> None:
        """Call before anything that needs the GPU. Its time awake is counted for whoever asked it
        for something last, and nobody may use all of a day's time."""
        gpu = self.hosting.get("gpu")
        if gpu is None:
            return
        cfg, most = self.settings.accounts, gpu.limit_s()
        limits = {
            **self._shared_limits(request, most, visitor=not user),
            who: most * cfg.caller_gpu_share,
        }
        with self._gpu_lock:
            day, spent = today(), gpu.spent_s()
            before = self._gpu_spent if self._gpu_day == day else 0.0
            # Below zero if the last caller did not start the GPU after all.
            self.store.add_seconds(self._gpu_names, spent - before)
            full = self.store.full("seconds", limits)
            if full is None:
                self._gpu_names = tuple(limits)
                if gpu.state() == "asleep":  # a start books its own time at once: so do we
                    self.store.add_seconds(limits, gpu.start_s)
                    spent += gpu.start_s
            self._gpu_spent, self._gpu_day = spent, day
        if full is None:
            return
        if full == VISITORS:
            part = "The GPU time without an account is used up today. Sign in, or"
        elif full == who:
            part = "You have used your part of today's GPU time. Please"
        else:
            part = "This network has used its part of today's GPU time. Please"
        raise HTTPException(429, f"{part} try again after 5:30 am India time (midnight UTC).")
