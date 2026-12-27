"""Saves a user's data on the Volume after each request that changed it."""

import logging
from collections.abc import Callable
from functools import wraps

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool

log = logging.getLogger(__name__)
_COUNTED = ("/api/chat", "/api/transcribe")  # they use up questions or GPU time


def log_failures(save: Callable[[str, bool], None]) -> Callable[[str, bool], None]:
    """What was asked for has been done in the working copy, so a failed save must not turn it into
    an error (a repeated sign-up would then find its own account).

    shortcut: the change is stored with the next save that works and is lost if the container ends
    before; retry in the background if the log ever shows this."""

    @wraps(save)
    def logged(user: str, chroma: bool) -> None:
        try:
            save(user, chroma)
        except Exception:
            log.exception("Could not save the data of %s", user)

    return logged


def save_after_writes(app: FastAPI, saved: Callable[[str, bool], None]) -> None:
    """`saved(user, chroma)` stores one user's files; the accounts file is the user "_accounts"."""

    @app.middleware("http")
    async def save(request: Request, call_next):
        response = await call_next(request)
        user = getattr(request.state, "user_id", None)
        path = request.url.path
        if request.method in ("POST", "PUT", "DELETE") and response.status_code < 400:
            if path.startswith("/api/auth/") and path != "/api/auth/refresh":
                await run_in_threadpool(saved, "_accounts", False)  # before the response
            elif path in _COUNTED or (user and path != "/api/documents/process"):  # saves by itself
                chroma = request.method == "DELETE" and path.startswith("/api/documents/")
                body = response.body_iterator

                async def then_save():
                    async for chunk in body:
                        yield chunk
                    if user:  # a visitor's chat is not kept
                        await run_in_threadpool(saved, user, chroma)
                    if path in _COUNTED:
                        await run_in_threadpool(saved, "_accounts", False)

                response.body_iterator = then_save()
        return response
