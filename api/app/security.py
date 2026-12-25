"""Blocks cross-site requests from other web pages to the local API.

A plain multipart POST from any website is a CORS "simple request" that the browser sends
without asking first. Requiring a custom header on every state-changing request forces a
preflight, which the CORS settings only allow for the app's own origin.
"""

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

HEADER = b"x-privaterag"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


class RequireAppHeader:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        unsafe = scope["type"] == "http" and scope["method"] in UNSAFE
        if unsafe and not dict(scope["headers"]).get(HEADER):
            response = JSONResponse({"detail": "Missing X-PrivateRAG header"}, status_code=403)
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
