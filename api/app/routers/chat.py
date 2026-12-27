import logging
import re
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask

from app import repo
from app.deps import ConnDep, StateDep
from app.schemas import Message, Scope, Session, SessionCreate
from app.services.chat import stream_answer
from app.sse import with_heartbeat
from app.state import AppState
from app.uploads import (
    IMAGE_TYPES,
    UPLOAD,
    account_room,
    image_extension,
    read_limited,
    require_room,
)

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)


def _require_session(conn: sqlite3.Connection, session_id: str) -> None:
    if repo.get_session(conn, session_id) is None:
        raise HTTPException(404, "Session not found")


@router.get("/sessions", response_model=list[Session])
def list_sessions(conn: ConnDep) -> list[dict]:
    return repo.list_sessions(conn)


@router.post("/sessions", response_model=Session, status_code=201)
def create_session(body: SessionCreate, conn: ConnDep) -> dict:
    return repo.create_session(conn, body.title)


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: str, state: StateDep, conn: ConnDep) -> Response:
    attachments = repo.session_attachments(conn, session_id)
    if not repo.delete_session(conn, session_id):
        raise HTTPException(404, "Session not found")
    for relative in attachments:
        try:
            (state.uploads_dir / relative).unlink(missing_ok=True)
        except OSError:  # e.g. still open on Windows; the chat itself is already gone
            log.warning("Could not remove an image of deleted chat %s", session_id)
    return Response(status_code=204)


@router.get("/sessions/{session_id}/messages", response_model=list[Message])
def list_messages(session_id: str, conn: ConnDep) -> list[dict]:
    _require_session(conn, session_id)
    return repo.list_messages(conn, session_id)


@router.get("/sessions/{session_id}/scope", response_model=Scope)
def get_scope(session_id: str, conn: ConnDep) -> Scope:
    _require_session(conn, session_id)
    return Scope(document_ids=repo.get_scope(conn, session_id))


@router.put("/sessions/{session_id}/scope", response_model=Scope)
def set_scope(session_id: str, body: Scope, conn: ConnDep) -> Scope:
    _require_session(conn, session_id)
    unknown = [d for d in body.document_ids if repo.get_document(conn, d) is None]
    if unknown:
        raise HTTPException(422, f"Unknown document ids: {', '.join(unknown)}")
    repo.set_scope(conn, session_id, body.document_ids)
    return Scope(document_ids=repo.get_scope(conn, session_id))


def _stoppable(
    state: AppState, session_id: str, stop: threading.Event, events: Iterator[str]
) -> Iterator[str]:
    """Lists the answer in `state.answering` until it has ended and is stored."""
    state.answering[session_id] = stop
    try:
        yield from events
    finally:
        if state.answering.get(session_id) is stop:
            del state.answering[session_id]


@router.post("/sessions/{session_id}/stop", status_code=204)
def stop_answer(session_id: str, state: StateDep, conn: ConnDep) -> Response:
    """Ends the answer being written, and returns once what it has so far is stored. The page asks
    for this because a proxy (Vercel, for the hosted copy) may not pass on a closed connection."""
    _require_session(conn, session_id)
    stop = state.answering.get(session_id)
    if stop is not None:
        stop.set()
        deadline = time.monotonic() + 5  # it ends at the model's next word
        while state.answering.get(session_id) is stop and time.monotonic() < deadline:
            time.sleep(0.02)
    return Response(status_code=204)


def _no_limit() -> None:
    """The local app counts no questions."""


@router.post("/chat")
def chat(
    request: Request,
    state: StateDep,
    conn: ConnDep,
    session_id: Annotated[str, Form()],
    content: Annotated[str, Form(max_length=8000)],
    kind: Annotated[Literal["text", "voice"], Form()] = "text",
    model: Annotated[str | None, Form()] = None,
    image: Annotated[UploadFile | None, File()] = None,
) -> StreamingResponse:
    _require_session(conn, session_id)
    if not content.strip():
        raise HTTPException(422, "Message is empty")
    # The hosted copy limits questions per day: counted only when nothing else refuses them
    count_question = getattr(request.state, "count_question", _no_limit)
    give_back = getattr(request.state, "give_back_question", _no_limit)
    attachment = None
    if image is not None:
        data = read_limited(image, state.settings.limits.max_image_mb)
        ext = image_extension(data[:16])
        if ext is None:
            raise HTTPException(400, "Attach a PNG, JPEG or WebP image")
        name = f"{uuid.uuid4().hex}.{ext}"
        with UPLOAD:
            if state.settings.accounts.enabled:
                require_room(len(data), account_room(state))
            count_question()
            (state.images_dir / name).write_bytes(data)
        attachment = f"images/{name}"
    else:
        count_question()
    answer = stream_answer(
        state,
        session_id=session_id,
        content=content.strip(),
        kind=kind,
        model=model,
        attachment=attachment,
        on_failure=give_back,
    )
    stop = threading.Event()
    stream = with_heartbeat(_stoppable(state, session_id, stop, answer), stop=stop)
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        background=BackgroundTask(stream.close),  # Starlette does not close it: Stop needs this
    )


_ATTACHMENT_NAME = re.compile(r"^[0-9a-f]{32}\.(png|jpg|webp)$")


@router.get("/attachments/{name}")
def attachment(name: str, state: StateDep) -> FileResponse:
    match = _ATTACHMENT_NAME.match(name)
    path = state.images_dir / name
    if match is None or not path.is_file():
        raise HTTPException(404, "Attachment not found")
    return FileResponse(path, media_type=IMAGE_TYPES[match.group(1)])
