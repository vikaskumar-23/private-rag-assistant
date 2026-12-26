"""All SQL lives here. Functions take an open connection and return plain dicts."""

import json
import sqlite3
import uuid
from datetime import UTC, datetime
from typing import Any

from app.rag.types import ChunkRecord


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def create_session(conn: sqlite3.Connection, title: str) -> dict[str, Any]:
    row = {"id": uuid.uuid4().hex, "title": title, "created_at": _now()}
    conn.execute("INSERT INTO sessions VALUES (:id, :title, :created_at)", row)
    return row


def list_sessions(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM sessions ORDER BY created_at DESC, rowid DESC")
    return [dict(r) for r in rows]


def get_session(conn: sqlite3.Connection, session_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return dict(row) if row else None


def rename_session(conn: sqlite3.Connection, session_id: str, title: str) -> None:
    conn.execute("UPDATE sessions SET title = ? WHERE id = ?", (title, session_id))


def session_attachments(conn: sqlite3.Connection, session_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT attachment_path FROM messages WHERE session_id = ? AND attachment_path IS NOT NULL",
        (session_id,),
    )
    return [r[0] for r in rows]


def delete_session(conn: sqlite3.Connection, session_id: str) -> bool:
    return conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,)).rowcount > 0


def add_message(
    conn: sqlite3.Connection,
    session_id: str,
    role: str,
    kind: str,
    content: str,
    attachment_path: str | None = None,
    citations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    created_at = _now()
    citations_json = json.dumps(citations) if citations is not None else None
    cursor = conn.execute(
        "INSERT INTO messages (session_id, role, kind, content, attachment_path,"
        " citations_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (session_id, role, kind, content, attachment_path, citations_json, created_at),
    )
    return {
        "id": cursor.lastrowid,
        "session_id": session_id,
        "role": role,
        "kind": kind,
        "content": content,
        "attachment_path": attachment_path,
        "citations": citations,
        "created_at": created_at,
    }


def _message(row: sqlite3.Row) -> dict[str, Any]:
    message = dict(row)
    raw = message.pop("citations_json")
    message["citations"] = json.loads(raw) if raw else None
    return message


def list_messages(
    conn: sqlite3.Connection, session_id: str, limit: int | None = None
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?",
        (session_id, -1 if limit is None else limit),
    ).fetchall()
    return [_message(r) for r in reversed(rows)]


def set_scope(conn: sqlite3.Connection, session_id: str, document_ids: list[str]) -> None:
    with conn:
        conn.execute("BEGIN")
        conn.execute("DELETE FROM session_documents WHERE session_id = ?", (session_id,))
        conn.executemany(
            "INSERT INTO session_documents VALUES (?, ?)",
            [(session_id, d) for d in dict.fromkeys(document_ids)],
        )


def get_scope(conn: sqlite3.Connection, session_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT document_id FROM session_documents WHERE session_id = ? ORDER BY document_id",
        (session_id,),
    )
    return [r[0] for r in rows]


def create_document(
    conn: sqlite3.Connection,
    document_id: str,
    filename: str,
    kind: str = "pdf",
    status: str = "added",
) -> None:
    conn.execute(
        "INSERT INTO documents (id, filename, pages, status, created_at, kind)"
        " VALUES (?, ?, NULL, ?, ?, ?)",
        (document_id, filename, status, _now(), kind),
    )


def claim_documents_to_process(
    conn: sqlite3.Connection, running: frozenset[str] = frozenset()
) -> list[dict[str, Any]]:
    """Mark every added or failed document as processing, and return them. Documents already
    "processing" are claimed too unless their id is in `running`: they were left by a process
    that stopped mid-run."""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT id, filename, kind FROM documents"
                " WHERE status IN ('added', 'failed', 'processing') ORDER BY created_at, rowid"
            )
            if r["id"] not in running
        ]
        conn.executemany(
            "UPDATE documents SET status = 'processing' WHERE id = ?", [(r["id"],) for r in rows]
        )
    return rows


def finish_document(conn: sqlite3.Connection, document_id: str, pages: int, status: str) -> None:
    conn.execute(
        "UPDATE documents SET pages = ?, status = ? WHERE id = ?", (pages, status, document_id)
    )


_DOCUMENT_SELECT = (
    "SELECT d.*, (SELECT COUNT(*) FROM chunks c WHERE c.document_id = d.id) AS chunks"
    " FROM documents d"
)


def list_documents(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(f"{_DOCUMENT_SELECT} ORDER BY d.created_at DESC, d.rowid DESC")
    return [dict(r) for r in rows]


def get_document(conn: sqlite3.Connection, document_id: str) -> dict[str, Any] | None:
    row = conn.execute(f"{_DOCUMENT_SELECT} WHERE d.id = ?", (document_id,)).fetchone()
    return dict(row) if row else None


def delete_document(conn: sqlite3.Connection, document_id: str) -> bool:
    return conn.execute("DELETE FROM documents WHERE id = ?", (document_id,)).rowcount > 0


def insert_chunks(conn: sqlite3.Connection, chunks: list[ChunkRecord]) -> None:
    with conn:
        conn.execute("BEGIN")
        conn.executemany(
            "INSERT INTO chunks VALUES (?, ?, ?, ?, ?)",
            [(c.id, c.document_id, c.page, c.idx, c.text) for c in chunks],
        )


def all_chunks(conn: sqlite3.Connection) -> list[ChunkRecord]:
    rows = conn.execute("SELECT id, document_id, page, idx, text FROM chunks ORDER BY rowid")
    return [ChunkRecord(*r) for r in rows]


def document_names(conn: sqlite3.Connection, document_ids: list[str]) -> dict[str, str]:
    marks = ",".join("?" * len(document_ids))
    rows = conn.execute(f"SELECT id, filename FROM documents WHERE id IN ({marks})", document_ids)
    return {r[0]: r[1] for r in rows}


def document_chunks(conn: sqlite3.Connection, document_id: str) -> list[ChunkRecord]:
    rows = conn.execute(
        "SELECT id, document_id, page, idx, text FROM chunks WHERE document_id = ?"
        " ORDER BY page, idx",
        (document_id,),
    )
    return [ChunkRecord(*r) for r in rows]
