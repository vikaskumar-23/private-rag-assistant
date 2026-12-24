"""SQLite connection and schema. Chunk vectors live in ChromaDB under the same chunk ids."""

import sqlite3
from pathlib import Path

DOCUMENTS_COLUMNS = """(
  id          TEXT PRIMARY KEY,
  filename    TEXT NOT NULL,
  pages       INTEGER,
  status      TEXT NOT NULL CHECK (status IN ('added', 'processing', 'ready', 'failed')),
  created_at  TEXT NOT NULL,
  kind        TEXT NOT NULL DEFAULT 'pdf' CHECK (kind IN ('pdf', 'image'))
)"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id          TEXT PRIMARY KEY,
  title       TEXT NOT NULL,
  created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id      TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  role            TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
  kind            TEXT NOT NULL CHECK (kind IN ('text', 'image', 'voice')),
  content         TEXT NOT NULL,
  attachment_path TEXT,
  citations_json  TEXT,
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);

CREATE TABLE IF NOT EXISTS documents {documents};

CREATE TABLE IF NOT EXISTS chunks (
  id           TEXT PRIMARY KEY,
  document_id  TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  page         INTEGER NOT NULL,
  idx          INTEGER NOT NULL,
  text         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);

CREATE TABLE IF NOT EXISTS session_documents (
  session_id   TEXT REFERENCES sessions(id) ON DELETE CASCADE,
  document_id  TEXT REFERENCES documents(id) ON DELETE CASCADE,
  PRIMARY KEY (session_id, document_id)
);
CREATE INDEX IF NOT EXISTS idx_session_documents_document ON session_documents(document_id);
""".replace("{documents}", DOCUMENTS_COLUMNS)


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    # SQLite only enforces ON DELETE CASCADE when this is set on each connection.
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


SCHEMA_VERSION = 2


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    if conn.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION:
        _migrate_documents(conn)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _migrate_documents(conn: sqlite3.Connection) -> None:
    """Version 2 adds the 'added' status and the kind column. SQLite cannot change a CHECK
    constraint in place, so the table is rebuilt (the documented 12-step procedure)."""
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'documents'").fetchone()[0]
    if "'added'" in sql:
        return
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        with conn:
            conn.execute("BEGIN")
            conn.execute(f"CREATE TABLE documents_v2 {DOCUMENTS_COLUMNS}")
            conn.execute(
                "INSERT INTO documents_v2 (id, filename, pages, status, created_at)"
                " SELECT id, filename, pages, status, created_at FROM documents"
            )
            conn.execute("DROP TABLE documents")
            conn.execute("ALTER TABLE documents_v2 RENAME TO documents")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
