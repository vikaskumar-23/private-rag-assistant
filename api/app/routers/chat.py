import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Form, HTTPException, Response
from fastapi.responses import StreamingResponse

from app import repo
from app.deps import ConnDep, StateDep
from app.schemas import Message, Session, SessionCreate
from app.services.chat import stream_answer
from app.sse import with_heartbeat

router = APIRouter(prefix="/api")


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
def delete_session(session_id: str, conn: ConnDep) -> Response:
    if not repo.delete_session(conn, session_id):
        raise HTTPException(404, "Session not found")
    return Response(status_code=204)


@router.get("/sessions/{session_id}/messages", response_model=list[Message])
def list_messages(session_id: str, conn: ConnDep) -> list[dict]:
    _require_session(conn, session_id)
    return repo.list_messages(conn, session_id)


@router.post("/chat")
def chat(
    state: StateDep,
    conn: ConnDep,
    session_id: Annotated[str, Form()],
    content: Annotated[str, Form(max_length=8000)],
    kind: Annotated[Literal["text", "voice"], Form()] = "text",
    model: Annotated[str | None, Form()] = None,
) -> StreamingResponse:
    _require_session(conn, session_id)
    if not content.strip():
        raise HTTPException(422, "Message is empty")
    stream = with_heartbeat(
        stream_answer(state, session_id=session_id, content=content.strip(), kind=kind, model=model)
    )
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
