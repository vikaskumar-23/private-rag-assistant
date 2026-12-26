"""accounts.sqlite made before Google sign-in: opened, upgraded and merged without losing a row."""

import sqlite3
from contextlib import closing
from pathlib import Path

from app.auth.store import AccountStore
from hosted.merge import merge_changes

# The users table of the first hosted version, as it is saved on the Volume.
OLD_USERS = """
CREATE TABLE users (
  id             TEXT PRIMARY KEY,
  email          TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash  TEXT NOT NULL,
  token_version  INTEGER NOT NULL DEFAULT 0,
  created_at     TEXT NOT NULL
)
"""
OLD_ROWS = [
    ("id-ann", "ann@example.com", "hash-a", 3, "2026-12-25T10:00:00+00:00"),
    ("id-bob", "bob@example.com", "hash-b", 0, "2026-12-26T10:00:00+00:00"),
]


def _run(path: Path, sql: str, *values) -> list[dict]:
    with closing(sqlite3.connect(path, isolation_level=None)) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(sql, values)]


def _old_db(path: Path) -> Path:
    _run(path, OLD_USERS)
    for row in OLD_ROWS:
        _run(path, "INSERT INTO users VALUES (?, ?, ?, ?, ?)", *row)
    return path


def _new_db(path: Path) -> Path:
    AccountStore(_old_db(path)).close()
    return path


def _users(path: Path) -> dict[str, dict]:
    return {r["id"]: r for r in _run(path, "SELECT * FROM users")}


def test_an_old_accounts_file_is_upgraded_and_keeps_its_rows(tmp_path):
    path = _old_db(tmp_path / "accounts.sqlite")
    for _ in range(3):  # every start of a container opens it again
        store = AccountStore(path)
        rows = [tuple(r) for r in store._run("SELECT * FROM users ORDER BY id")]
        assert rows == [(*row, None) for row in OLD_ROWS]
        store.close()
    store = AccountStore(path)
    made = store.create_user("cat@example.com", "", "sub-cat")
    assert made and store.by_google("sub-cat") == made
    assert store.create_user("dan@example.com", "", "sub-cat") is None  # one account per sub
    assert store.by_google("sub-unknown") is None
    store.close()


def test_two_connections_can_upgrade_the_same_file(tmp_path):
    """The hosted copy opens the file twice at start-up."""
    path = _old_db(tmp_path / "accounts.sqlite")
    first, second = AccountStore(path), AccountStore(path)
    assert second.link_google("id-ann", "sub-ann")
    assert first.by_google("sub-ann")["id"] == "id-ann"
    first.close(), second.close()


def test_a_link_never_replaces_another_google_account(tmp_path):
    store = AccountStore(_old_db(tmp_path / "accounts.sqlite"))
    assert store.link_google("id-ann", "sub-ann")
    assert not store.link_google("id-ann", "sub-other")
    assert not store.link_google("id-bob", "sub-ann")
    assert store.by_google("sub-ann")["id"] == "id-ann"
    store.close()


def test_merging_a_file_without_the_column_keeps_the_google_link(tmp_path):
    """The old container of a redeploy saves its older schema after someone linked Google."""
    base, theirs = _old_db(tmp_path / "base"), _old_db(tmp_path / "theirs")
    ours = _new_db(tmp_path / "ours")
    _run(ours, "UPDATE users SET google_sub = 'sub-ann' WHERE id = 'id-ann'")
    _run(theirs, "UPDATE users SET token_version = 4 WHERE id = 'id-ann'")
    merge_changes(ours, base, theirs, deletions=True)
    ann = _users(ours)["id-ann"]
    assert (ann["google_sub"], ann["token_version"]) == ("sub-ann", 4)


def test_deletions_and_links_are_merged_when_the_common_version_is_older(tmp_path):
    """Two new containers whose last common version was saved before the column existed."""
    base = _old_db(tmp_path / "base")
    ours, theirs = _new_db(tmp_path / "ours"), _new_db(tmp_path / "theirs")
    _run(ours, "DELETE FROM users WHERE id = 'id-ann'")
    _run(theirs, "DELETE FROM users WHERE id = 'id-bob'")
    merge_changes(ours, base, theirs, deletions=True)
    assert _users(ours) == {}  # neither deleted account comes back

    ours, theirs = _new_db(tmp_path / "ours2"), _new_db(tmp_path / "theirs2")
    _run(theirs, "UPDATE users SET google_sub = 'sub-bob' WHERE id = 'id-bob'")
    merge_changes(ours, base, theirs, deletions=True)
    assert _users(ours)["id-bob"]["google_sub"] == "sub-bob"


def test_a_merge_never_removes_another_account_with_the_same_google_id(tmp_path):
    base = _new_db(tmp_path / "base")
    ours, theirs = _new_db(tmp_path / "ours"), _new_db(tmp_path / "theirs")
    _run(ours, "UPDATE users SET google_sub = 'sub-1' WHERE id = 'id-ann'")
    _run(theirs, "UPDATE users SET google_sub = 'sub-1' WHERE id = 'id-bob'")
    merge_changes(ours, base, theirs, deletions=True)
    users = _users(ours)
    assert users["id-ann"]["google_sub"] == "sub-1"
    assert users["id-bob"]["google_sub"] is None
