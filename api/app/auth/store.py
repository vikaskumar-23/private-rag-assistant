"""accounts.sqlite: users and daily counts. Each user's own data lives in their folder."""

import hashlib
import hmac
import sqlite3
import threading
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id             TEXT PRIMARY KEY,
  email          TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash  TEXT NOT NULL,   -- '' for an account that only signs in with Google
  token_version  INTEGER NOT NULL DEFAULT 0,
  created_at     TEXT NOT NULL,
  google_sub     TEXT             -- Google's id for the person, never their token
);
CREATE TABLE IF NOT EXISTS usage (
  who        TEXT NOT NULL,   -- user id, 'addr:<hmac>', 'visitors' or 'server'
  day        TEXT NOT NULL,
  questions  INTEGER NOT NULL DEFAULT 0,
  signups    INTEGER NOT NULL DEFAULT 0,
  seconds    REAL NOT NULL DEFAULT 0,  -- hosted copy: GPU time this caller caused
  PRIMARY KEY (who, day)
);
CREATE TABLE IF NOT EXISTS gpu_time (  -- hosted copy: how long the GPU worker was awake each day
  day      TEXT PRIMARY KEY,
  seconds  REAL NOT NULL DEFAULT 0,
  starts   INTEGER NOT NULL DEFAULT 0
);
"""


def today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def address_key(address: str, secret: str) -> str:
    """Addresses are only kept as an HMAC with a server secret, and only for two days."""
    return "addr:" + hmac.new(secret.encode(), address.encode(), hashlib.sha256).hexdigest()[:24]


class AccountStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Requests run in several threads and share this one connection. Without the lock, one
        # thread can read the row of another thread's query: another person's account.
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)
        self._add_new_columns()
        self._forget_old_addresses()

    def _add_new_columns(self) -> None:
        """Files saved by an older version lack these; adding them leaves every row alone."""
        for table, column, kind in (
            ("users", "google_sub", "TEXT"),
            ("usage", "seconds", "REAL NOT NULL DEFAULT 0"),
        ):
            if column not in {c["name"] for c in self.conn.execute(f"PRAGMA table_info({table})")}:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_google ON users (google_sub)")

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def _run(self, sql: str, values: tuple = ()) -> list[sqlite3.Row]:
        """Run one statement and read all its rows before another thread may start one."""
        with self._lock:
            return self.conn.execute(sql, values).fetchall()

    def create_user(
        self, email: str, password_hash: str, google_sub: str | None = None
    ) -> dict[str, Any] | None:
        user_id = str(uuid.uuid4())
        try:
            self._run(
                "INSERT INTO users (id, email, password_hash, created_at, google_sub)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    user_id,
                    email.strip().lower(),
                    password_hash,
                    datetime.now(UTC).isoformat(),
                    google_sub,
                ),
            )
        except sqlite3.IntegrityError:
            return None
        return self.get(user_id)

    def get(self, user_id: str) -> dict[str, Any] | None:
        rows = self._run("SELECT * FROM users WHERE id = ?", (user_id,))
        return dict(rows[0]) if rows else None

    def by_email(self, email: str) -> dict[str, Any] | None:
        rows = self._run("SELECT * FROM users WHERE email = ?", (email.strip().lower(),))
        return dict(rows[0]) if rows else None

    def by_google(self, google_sub: str) -> dict[str, Any] | None:
        rows = self._run("SELECT * FROM users WHERE google_sub = ?", (google_sub,))
        return dict(rows[0]) if rows else None

    def link_google(self, user_id: str, google_sub: str, remove_password: bool = False) -> bool:
        """False if the account or this Google id is linked already. Removing the password also
        ends every session that was started with it."""
        changes = "google_sub = ?"
        if remove_password:
            changes += ", password_hash = '', token_version = token_version + 1"
        sql = f"UPDATE users SET {changes} WHERE id = ? AND google_sub IS NULL RETURNING id"
        try:
            return bool(self._run(sql, (google_sub, user_id)))
        except sqlite3.IntegrityError:
            return False

    def bump_version(self, user_id: str) -> None:
        self._run("UPDATE users SET token_version = token_version + 1 WHERE id = ?", (user_id,))

    def delete(self, user_id: str) -> None:
        with self._lock, self.conn:
            self.conn.execute("BEGIN")
            self.conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            self.conn.execute("DELETE FROM usage WHERE who = ?", (user_id,))

    def count(self, who: str, column: str = "questions") -> float:
        rows = self._run(f"SELECT {column} FROM usage WHERE who = ? AND day = ?", (who, today()))
        return rows[0][0] if rows else 0

    def full(self, column: str, limits: dict[str, float]) -> str | None:
        """The first name that is at its limit today."""
        return next((w for w, limit in limits.items() if self.count(w, column) >= limit), None)

    def take(self, column: str, limits: dict[str, float]) -> str | None:
        """Count one for every name if all are still under their limits; otherwise return the one
        that is not. In one step, so parallel requests cannot all pass the check first."""
        assert column in ("questions", "signups")
        with self._lock, self.conn:
            self.conn.execute("BEGIN")
            self._forget_old_addresses()
            for who, limit in limits.items():
                row = self.conn.execute(
                    f"SELECT {column} FROM usage WHERE who = ? AND day = ?", (who, today())
                ).fetchone()
                if (row[0] if row else 0) >= limit:
                    return who
            for who in limits:
                self.conn.execute(
                    f"INSERT INTO usage (who, day, {column}) VALUES (?, ?, 1)"
                    f" ON CONFLICT (who, day) DO UPDATE SET {column} = {column} + 1",
                    (who, today()),
                )
        return None

    def give_back(self, column: str, who: str) -> None:
        assert column in ("questions", "signups")
        self._run(
            f"UPDATE usage SET {column} = {column} - 1 WHERE who = ? AND day = ?", (who, today())
        )

    def add_seconds(self, names: Iterable[str], seconds: float) -> None:
        for who in names:
            self._run(
                "INSERT INTO usage (who, day, seconds) VALUES (?, ?, ?)"
                " ON CONFLICT (who, day) DO UPDATE SET seconds = seconds + excluded.seconds",
                (who, today(), seconds),
            )

    def gpu_today(self) -> tuple[float, int]:
        """Seconds the GPU worker was awake today, and how often it started."""
        rows = self._run("SELECT seconds, starts FROM gpu_time WHERE day = ?", (today(),))
        return (rows[0][0], rows[0][1]) if rows else (0.0, 0)

    def add_gpu(self, seconds: float, start: bool = False) -> None:
        self._run(
            "INSERT INTO gpu_time (day, seconds, starts) VALUES (?, ?, ?)"
            " ON CONFLICT (day) DO UPDATE SET seconds = seconds + excluded.seconds,"
            " starts = starts + excluded.starts",
            (today(), seconds, int(start)),
        )

    def _forget_old_addresses(self) -> None:  # keeps today and yesterday
        cutoff = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%d")
        self.conn.execute("DELETE FROM usage WHERE who LIKE 'addr:%' AND day < ?", (cutoff,))
