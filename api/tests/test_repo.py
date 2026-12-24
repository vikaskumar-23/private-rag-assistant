import sqlite3

import pytest

from app import repo
from app.rag.types import ChunkRecord


def _doc_with_chunks(conn: sqlite3.Connection, doc_id: str, n: int) -> None:
    repo.create_document(conn, doc_id, f"{doc_id}.pdf")
    repo.insert_chunks(
        conn, [ChunkRecord(f"{doc_id}:1:{i}", doc_id, 1, i, f"text {i}") for i in range(n)]
    )
    repo.finish_document(conn, doc_id, pages=1, status="ready")


def test_deleting_session_removes_messages_and_scope(conn: sqlite3.Connection) -> None:
    session = repo.create_session(conn, "Leave rules")
    _doc_with_chunks(conn, "d1", 2)
    repo.add_message(conn, session["id"], "user", "text", "hi")
    repo.set_scope(conn, session["id"], ["d1"])

    assert repo.delete_session(conn, session["id"]) is True

    assert conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM session_documents").fetchone()[0] == 0
    assert repo.delete_session(conn, session["id"]) is False


def test_deleting_document_removes_chunks_and_scope(conn: sqlite3.Connection) -> None:
    session = repo.create_session(conn, "s")
    _doc_with_chunks(conn, "d1", 3)
    _doc_with_chunks(conn, "d2", 1)
    repo.set_scope(conn, session["id"], ["d1", "d2"])

    assert repo.delete_document(conn, "d1") is True

    assert repo.get_scope(conn, session["id"]) == ["d2"]
    assert [c.document_id for c in repo.all_chunks(conn)] == ["d2"]


def test_list_documents_reports_chunk_counts(conn: sqlite3.Connection) -> None:
    _doc_with_chunks(conn, "d1", 3)
    repo.create_document(conn, "d2", "pending.pdf")

    docs = {d["id"]: d for d in repo.list_documents(conn)}

    assert docs["d1"]["chunks"] == 3
    assert docs["d1"]["status"] == "ready"
    assert docs["d2"]["chunks"] == 0
    assert docs["d2"]["status"] == "processing"


def test_citations_round_trip_as_json(conn: sqlite3.Connection) -> None:
    session = repo.create_session(conn, "s")
    citations = [{"n": 1, "document_id": "d1", "page": 4}]
    repo.add_message(conn, session["id"], "assistant", "text", "answer [1]", citations=citations)

    (message,) = repo.list_messages(conn, session["id"])

    assert message["citations"] == citations
    assert message["attachment_path"] is None


def test_list_messages_limit_returns_latest_in_order(conn: sqlite3.Connection) -> None:
    session = repo.create_session(conn, "s")
    for i in range(5):
        repo.add_message(conn, session["id"], "user", "text", f"m{i}")

    latest = repo.list_messages(conn, session["id"], limit=2)

    assert [m["content"] for m in latest] == ["m3", "m4"]


def test_invalid_role_is_rejected_by_schema(conn: sqlite3.Connection) -> None:
    session = repo.create_session(conn, "s")
    with pytest.raises(sqlite3.IntegrityError):
        repo.add_message(conn, session["id"], "system", "text", "nope")


def test_set_scope_replaces_previous_scope(conn: sqlite3.Connection) -> None:
    session = repo.create_session(conn, "s")
    _doc_with_chunks(conn, "d1", 1)
    _doc_with_chunks(conn, "d2", 1)
    repo.set_scope(conn, session["id"], ["d1", "d2"])
    repo.set_scope(conn, session["id"], ["d2"])
    assert repo.get_scope(conn, session["id"]) == ["d2"]


def test_old_databases_are_migrated_without_losing_rows(tmp_path) -> None:
    from app import db

    conn = db.connect(tmp_path / "old.sqlite")
    conn.executescript(
        """
        CREATE TABLE documents (id TEXT PRIMARY KEY, filename TEXT NOT NULL, pages INTEGER,
          status TEXT NOT NULL CHECK (status IN ('processing', 'ready', 'failed')),
          created_at TEXT NOT NULL);
        CREATE TABLE chunks (id TEXT PRIMARY KEY,
          document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
          page INTEGER NOT NULL, idx INTEGER NOT NULL, text TEXT NOT NULL);
        INSERT INTO documents VALUES ('d1', 'a.pdf', 2, 'ready', '2026-12-01');
        INSERT INTO chunks VALUES ('d1:1:0', 'd1', 1, 0, 'hello');
        """
    )
    db.init_schema(conn)
    db.init_schema(conn)  # running it again is harmless
    row = conn.execute("SELECT status, kind FROM documents WHERE id = 'd1'").fetchone()
    assert tuple(row) == ("ready", "pdf")
    conn.execute(
        "INSERT INTO documents (id, filename, status, created_at)"
        " VALUES ('d2', 'b.png', 'added', 'x')"
    )
    assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 1
    conn.execute("DELETE FROM documents WHERE id = 'd1'")  # cascade still works after the rebuild
    assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0
