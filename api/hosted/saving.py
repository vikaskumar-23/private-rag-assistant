"""Saves a user's data on the Volume after each request that changed it."""

from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool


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
            elif user and path != "/api/documents/process":
                chroma = request.method == "DELETE" and path.startswith("/api/documents/")
                body = response.body_iterator

                async def then_save():
                    async for chunk in body:
                        yield chunk
                    await run_in_threadpool(saved, user, chroma)
                    if path == "/api/chat":
                        await run_in_threadpool(saved, "_accounts", False)  # question counts

                response.body_iterator = then_save()
        return response
