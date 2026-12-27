"""FastAPI application factory. Run with: uvicorn app.main:create_app --factory --port 8101"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import load_settings
from app.routers import chat, documents, results, system, transcribe
from app.security import RequireAppHeader
from app.state import AppState


def create_app(state: AppState | None = None) -> FastAPI:
    state = state or AppState.create(load_settings())
    app = FastAPI(
        title="PrivateRAG API",
        version="0.1.0",
        description="Local document assistant: chat, retrieval, transcription and eval reports.",
    )
    app.state.prag = state
    app.add_middleware(RequireAppHeader)
    if not state.settings.accounts.enabled:
        # Without a login, a website that points its own name at this computer ("DNS rebinding")
        # would count as the same site and could read everything.
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.exception_handler(UnicodeEncodeError)
    def not_text(request: Request, exc: UnicodeEncodeError) -> JSONResponse:
        # JSON may hold half of a surrogate pair ("\\ud800"), which no database or reply can hold.
        return JSONResponse({"detail": "The text has characters that cannot be read"}, 422)

    # Added last, so it is the outermost layer and also answers preflight requests.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=state.settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(system.router)
    app.include_router(chat.router)
    app.include_router(documents.router)
    app.include_router(transcribe.router)
    app.include_router(results.router)
    if state.settings.accounts.enabled:  # the hosted copy only
        from app.auth import routes as auth_routes
        from app.auth.accounts import Accounts
        from app.deps import get_state

        app.state.accounts = Accounts(state, getattr(state, "hosting", None))
        app.dependency_overrides[get_state] = app.state.accounts.state_for
        app.include_router(auth_routes.router)
    return app
